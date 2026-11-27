"""Dashboard API routes for CodeTrust frontend."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from codetrust.api.deps import get_db
from codetrust.db.models.audit import AuditLog
from codetrust.db.models.base import AnalysisStatus, TriggerType
from codetrust.db.models.findings import Finding
from codetrust.db.models.github import PullRequest, Repository
from codetrust.db.models.runs import AnalysisRun, LLMCall

router = APIRouter(prefix="/api/v1", tags=["dashboard"])

# Constants for linting
MAX_IN_PROGRESS_HEALTHY = 100
SHA_DISPLAY_LENGTH = 12


# ---- Pydantic Response Schemas ----


class TrustScoreDimension(BaseModel):
    """Trust score dimension breakdown."""

    dimension: str
    score: float | None = None
    state: str | None = None
    coverage: float | None = None


class ConfidenceInterval(BaseModel):
    """Trust score confidence interval."""

    lower: int | None = None
    upper: int | None = None
    margin: int | None = None


class PhaseStatus(BaseModel):
    """Individual phase execution status."""

    name: str
    status: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    error: str | None = None


class LLMCallSummary(BaseModel):
    """LLM call summary for a run."""

    purpose: str
    provider: str
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    avg_latency_ms: float | None = None


class FindingSummary(BaseModel):
    """Finding summary for dashboard."""

    id: UUID
    cwe_ids: list[str]
    category: str
    severity: str
    confidence_tier: str
    status: str
    file_path: str
    line_start: int
    line_end: int
    title: str
    description: str
    snippet: str | None = None
    llm_verdict: str | None = None
    llm_confidence: float | None = None
    llm_rationale: str | None = None
    score_impact: float


class RunListItem(BaseModel):
    """Paginated run list item."""

    id: UUID
    repository: str
    pr_number: int
    branch: str
    commit_sha: str
    status: str
    current_phase: str | None = None
    trust_score: int | None = None
    confidence_interval: ConfidenceInterval | None = None
    queued_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class PaginatedRuns(BaseModel):
    """Paginated runs response."""

    items: list[RunListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class OverviewStats(BaseModel):
    """Dashboard overview statistics."""

    total_runs: int
    completed: int
    failed: int
    in_progress: int
    queued: int
    average_trust_score: float | None = None
    total_llm_cost_usd: float
    worker_health: str
    queue_depth: int


class RepositorySummary(BaseModel):
    """Repository summary for dashboard."""

    id: UUID
    full_name: str
    is_enabled: bool
    gate_threshold: int
    gate_mode: str
    total_runs: int
    average_trust_score: float | None = None

    model_config = ConfigDict(from_attributes=True)


class RunDetail(BaseModel):
    """Full run details for single run view."""

    id: UUID
    repository: str
    pr_number: int
    pr_title: str
    branch: str
    commit_sha: str
    status: str
    status_reason: str | None = None
    current_phase: str | None = None
    failed_phase: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    trigger_type: str
    attempt: int
    max_attempts: int
    trust_score: int | None = None
    confidence_interval: ConfidenceInterval | None = None
    dimension_scores: list[TrustScoreDimension] = []
    queued_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None
    engine_version: str
    rubric_version: str
    scoring_version: str
    sandbox_image_digest: str | None = None
    phase_statuses: list[PhaseStatus] = []
    findings: list[FindingSummary] = []
    llm_breakdown: list[LLMCallSummary] = []
    total_llm_calls: int = 0
    total_llm_cost_usd: float = 0
    verified_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    gate_threshold: int | None = None
    gate_value: int | None = None
    conclusion: str | None = None

    model_config = ConfigDict(from_attributes=True)


class RerunResponse(BaseModel):
    """Response for rerun endpoint."""

    success: bool
    run_id: UUID
    new_status: str
    message: str


# ---- Helper Functions ----


def _get_active_statuses() -> list[AnalysisStatus]:
    """Get list of active (in-progress) statuses."""
    return [
        AnalysisStatus.CLONING,
        AnalysisStatus.TRIAGING,
        AnalysisStatus.STATIC_SCANNING,
        AnalysisStatus.GENERATING_TESTS,
        AnalysisStatus.MUTATION_TESTING,
        AnalysisStatus.SANDBOX_EXECUTING,
        AnalysisStatus.SCORING,
        AnalysisStatus.REPORTING,
    ]


def _get_current_phase(run: AnalysisRun) -> str | None:
    """Determine current phase from run status and events."""
    if run.status in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL_COMPLETED):
        return "COMPLETED"
    if run.status in (AnalysisStatus.FAILED, AnalysisStatus.TIMED_OUT, AnalysisStatus.CANCELLED):
        return "FAILED"
    if run.status == AnalysisStatus.QUEUED:
        return "QUEUED"
    return run.status.value


def _build_phase_statuses(run: AnalysisRun) -> list[PhaseStatus]:
    """Build phase status list from run events and status."""
    phases = [
        "CLONING",
        "TRIAGING",
        "STATIC_SCANNING",
        "GENERATING_TESTS",
        "MUTATION_TESTING",
        "SANDBOX_EXECUTING",
        "SCORING",
        "REPORTING",
    ]
    statuses = []
    for phase in phases:
        phase_status = "PENDING"
        started_at = None
        finished_at = None
        duration_ms = None
        error = None

        if run.status == AnalysisStatus.QUEUED:
            phase_status = "PENDING"
        elif run.status == phase:
            phase_status = "IN_PROGRESS"
            started_at = run.started_at
        elif run.status in (AnalysisStatus.FAILED, AnalysisStatus.TIMED_OUT) and run.failed_phase == phase:
            phase_status = "FAILED"
            error = run.error_detail
        elif run.finished_at and phase != "REPORTING":
            # Check if phase completed before current status
            phase_idx = phases.index(phase)
            current_idx = (
                phases.index(run.status.value)
                if run.status in [AnalysisStatus(s) for s in phases]
                else len(phases)
            )
            if phase_idx < current_idx or (
                phase_idx == current_idx
                and run.status in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL_COMPLETED)
            ):
                phase_status = "COMPLETED"
            elif phase_idx > current_idx:
                phase_status = "PENDING"

        if phase_status != "PENDING":
            statuses.append(
                PhaseStatus(
                    name=phase,
                    status=phase_status,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                    error=error,
                )
            )

    return statuses


def _build_confidence_interval(run: AnalysisRun) -> ConfidenceInterval | None:
    """Build confidence interval from run data."""
    if run.score_lower is None or run.score_upper is None:
        return None
    return ConfidenceInterval(
        lower=run.score_lower,
        upper=run.score_upper,
        margin=run.confidence_margin,
    )


def _build_dimension_scores(run: AnalysisRun) -> list[TrustScoreDimension]:
    """Build trust score dimension breakdown."""
    dims = []
    for dim in ["E", "M", "S", "C", "D"]:
        score = getattr(run, f"{dim.lower()}_score", None)
        state = getattr(run, f"{dim.lower()}_state", None)
        coverage = getattr(run, f"{dim.lower()}_coverage", None)
        if score is not None:
            dims.append(
                TrustScoreDimension(
                    dimension=dim,
                    score=float(score),
                    state=state.value if state else None,
                    coverage=float(coverage) if coverage else None,
                )
            )
    return dims


def _build_llm_breakdown(run: AnalysisRun, session: Session) -> list[LLMCallSummary]:
    """Build LLM call breakdown by purpose/provider/model."""
    stmt = (
        select(
            LLMCall.purpose,
            LLMCall.provider,
            LLMCall.model,
            func.count(LLMCall.id).label("calls"),
            func.sum(LLMCall.input_tokens).label("input_tokens"),
            func.sum(LLMCall.output_tokens).label("output_tokens"),
            func.sum(LLMCall.cost_usd).label("cost_usd"),
            func.avg(LLMCall.latency_ms).label("avg_latency_ms"),
        )
        .where(LLMCall.analysis_run_id == run.id)
        .group_by(LLMCall.purpose, LLMCall.provider, LLMCall.model)
    )
    results = session.execute(stmt).all()

    breakdown = []
    for row in results:
        breakdown.append(
            LLMCallSummary(
                purpose=row.purpose.value,
                provider=row.provider,
                model=row.model,
                calls=row.calls,
                input_tokens=row.input_tokens or 0,
                output_tokens=row.output_tokens or 0,
                cost_usd=float(row.cost_usd or 0),
                avg_latency_ms=float(row.avg_latency_ms) if row.avg_latency_ms else None,
            )
        )
    return breakdown


def _truncate_sha(sha: str) -> str:
    """Truncate SHA for display."""
    return sha[:SHA_DISPLAY_LENGTH] + "..." if len(sha) > SHA_DISPLAY_LENGTH else sha


def _worker_health_status(in_progress: int) -> str:
    """Determine worker health status."""
    return "healthy" if in_progress < MAX_IN_PROGRESS_HEALTHY else "degraded"


# ---- Endpoints ----


@router.get("/overview", response_model=OverviewStats)
async def get_overview(
    db: Session = Depends(get_db),  # noqa: B008
) -> OverviewStats:
    """Get aggregate dashboard statistics."""
    # Total runs
    total_runs = db.scalar(select(func.count(AnalysisRun.id))) or 0

    # Completed runs
    completed = (
        db.scalar(
            select(func.count(AnalysisRun.id)).where(
                AnalysisRun.status.in_([AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL_COMPLETED])
            )
        )
        or 0
    )

    # Failed runs
    failed = (
        db.scalar(
            select(func.count(AnalysisRun.id)).where(
                AnalysisRun.status.in_(
                    [
                        AnalysisStatus.FAILED,
                        AnalysisStatus.TIMED_OUT,
                        AnalysisStatus.CANCELLED,
                    ]
                )
            )
        )
        or 0
    )

    # In-progress runs
    active_statuses = _get_active_statuses()
    in_progress = (
        db.scalar(select(func.count(AnalysisRun.id)).where(AnalysisRun.status.in_(active_statuses))) or 0
    )

    # Queued runs
    queued = (
        db.scalar(select(func.count(AnalysisRun.id)).where(AnalysisRun.status == AnalysisStatus.QUEUED)) or 0
    )

    # Average trust score (completed runs only)
    avg_trust = db.scalar(
        select(func.avg(AnalysisRun.trust_score)).where(
            AnalysisRun.status.in_([AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL_COMPLETED]),
            AnalysisRun.trust_score.is_not(None),
        )
    )
    average_trust_score = float(avg_trust) if avg_trust else None

    # Total LLM cost
    total_cost = db.scalar(select(func.sum(AnalysisRun.llm_cost_usd))) or 0

    # Worker/queue health
    worker_health = _worker_health_status(in_progress)
    queue_depth = queued

    return OverviewStats(
        total_runs=total_runs,
        completed=completed,
        failed=failed,
        in_progress=in_progress,
        queued=queued,
        average_trust_score=average_trust_score,
        total_llm_cost_usd=float(total_cost),
        worker_health=worker_health,
        queue_depth=queue_depth,
    )


@router.get("/runs", response_model=PaginatedRuns)
async def list_runs(
    *,
    db: Session = Depends(get_db),  # noqa: B008
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    status_filter: str | None = Query(None, description="Filter by run status", alias="status"),
    repository: str | None = Query(None, description="Filter by repository full name"),
    search: str | None = Query(None, description="Search in PR title, branch, or commit SHA"),
) -> PaginatedRuns:
    """List verification runs with pagination and filtering."""
    # Build base query with joins
    stmt = (
        select(
            AnalysisRun,
            Repository.full_name,
            PullRequest.number,
            PullRequest.head_ref,
            AnalysisRun.head_sha,
        )
        .join(Repository, AnalysisRun.repository_id == Repository.id)
        .join(PullRequest, AnalysisRun.pull_request_id == PullRequest.id)
    )

    # Apply filters
    if status_filter:
        try:
            status_enum = AnalysisStatus(status_filter.upper())
        except ValueError as err:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status: {status_filter}",
            ) from err
        stmt = stmt.where(AnalysisRun.status == status_enum)

    if repository:
        stmt = stmt.where(Repository.full_name.ilike(f"%{repository}%"))

    if search:
        search_term = f"%{search}%"
        stmt = stmt.where(
            PullRequest.title.ilike(search_term)
            | PullRequest.head_ref.ilike(search_term)
            | PullRequest.base_ref.ilike(search_term)
            | AnalysisRun.head_sha.ilike(search_term)
            | AnalysisRun.base_sha.ilike(search_term)
        )

    # Get total count
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalar(count_stmt) or 0

    # Apply pagination and ordering
    stmt = stmt.order_by(AnalysisRun.queued_at.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    # Execute
    results = db.execute(stmt).all()

    # Build response items
    items = []
    for run, repo_name, pr_number, branch, commit_sha in results:
        items.append(
            RunListItem(
                id=run.id,
                repository=repo_name,
                pr_number=pr_number,
                branch=branch,
                commit_sha=_truncate_sha(commit_sha),
                status=run.status.value,
                current_phase=_get_current_phase(run),
                trust_score=run.trust_score,
                confidence_interval=_build_confidence_interval(run),
                queued_at=run.queued_at,
                started_at=run.started_at,
                finished_at=run.finished_at,
            )
        )

    total_pages = (total + page_size - 1) // page_size

    return PaginatedRuns(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/runs/{run_id}", response_model=RunDetail)
async def get_run(
    run_id: UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> RunDetail:
    """Get full run details including phases, findings, and LLM breakdown."""
    run = db.get(AnalysisRun, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run {run_id} not found",
        )

    # Load relationships
    repo = db.get(Repository, run.repository_id)
    pr = db.get(PullRequest, run.pull_request_id)

    if not repo or not pr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Associated repository or PR not found",
        )

    # Build phase statuses
    phase_statuses = _build_phase_statuses(run)

    # Build findings
    findings_stmt = select(Finding).where(Finding.analysis_run_id == run_id)
    findings = db.execute(findings_stmt).scalars().all()

    finding_summaries = [
        FindingSummary(
            id=f.id,
            cwe_ids=list(f.cwe_ids),
            category=f.category.value,
            severity=f.severity.value,
            confidence_tier=f.confidence_tier.value,
            status=f.status.value,
            file_path=f.file_path,
            line_start=f.line_start,
            line_end=f.line_end,
            title=f.title,
            description=f.description,
            snippet=f.snippet,
            llm_verdict=f.llm_verdict.value if f.llm_verdict else None,
            llm_confidence=float(f.llm_confidence) if f.llm_confidence else None,
            llm_rationale=f.llm_rationale,
            score_impact=float(f.score_impact),
        )
        for f in findings
    ]

    # Build LLM breakdown
    llm_breakdown = _build_llm_breakdown(run, db)

    return RunDetail(
        id=run.id,
        repository=repo.full_name,
        pr_number=pr.number,
        pr_title=pr.title,
        branch=pr.head_ref,
        commit_sha=run.head_sha,
        status=run.status.value,
        status_reason=run.status_reason,
        current_phase=_get_current_phase(run),
        failed_phase=run.failed_phase,
        error_code=run.error_code,
        error_detail=run.error_detail,
        trigger_type=run.trigger_type.value,
        attempt=run.attempt,
        max_attempts=run.max_attempts,
        trust_score=run.trust_score,
        confidence_interval=_build_confidence_interval(run),
        dimension_scores=_build_dimension_scores(run),
        queued_at=run.queued_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_ms=run.duration_ms,
        engine_version=run.engine_version,
        rubric_version=run.rubric_version,
        scoring_version=run.scoring_version,
        sandbox_image_digest=run.sandbox_image_digest,
        phase_statuses=phase_statuses,
        findings=finding_summaries,
        llm_breakdown=llm_breakdown,
        total_llm_calls=run.llm_calls,
        total_llm_cost_usd=float(run.llm_cost_usd),
        verified_count=run.verified_count,
        high_count=run.high_count,
        medium_count=run.medium_count,
        low_count=run.low_count,
        gate_threshold=run.gate_threshold,
        gate_value=run.gate_value,
        conclusion=run.conclusion.value if run.conclusion else None,
    )


@router.post("/runs/{run_id}/rerun", response_model=RerunResponse)
async def rerun_run(
    run_id: UUID,
    db: Session = Depends(get_db),  # noqa: B008
) -> RerunResponse:
    """Re-enqueue a completed/failed run back to QUEUED."""
    run = db.get(AnalysisRun, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run {run_id} not found",
        )

    # Only allow rerun of terminal states
    terminal_states = [
        AnalysisStatus.COMPLETED,
        AnalysisStatus.PARTIAL_COMPLETED,
        AnalysisStatus.FAILED,
        AnalysisStatus.TIMED_OUT,
        AnalysisStatus.CANCELLED,
    ]
    if run.status not in terminal_states:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot rerun run in status {run.status.value}",
        )

    # Create new run with incremented run_number
    max_run_number = (
        db.scalar(
            select(func.max(AnalysisRun.run_number)).where(AnalysisRun.pull_request_id == run.pull_request_id)
        )
        or 0
    )

    new_run = AnalysisRun(
        org_id=run.org_id,
        repository_id=run.repository_id,
        pull_request_id=run.pull_request_id,
        run_number=max_run_number + 1,
        trigger_type=TriggerType.MANUAL_RERUN,
        head_sha=run.head_sha,
        base_sha=run.base_sha,
        engine_version=run.engine_version,
        rubric_version=run.rubric_version,
        scoring_version=run.scoring_version,
        sandbox_image_digest=run.sandbox_image_digest,
        config_snapshot=run.config_snapshot,
        risk_profile=run.risk_profile,
        gate_threshold=run.gate_threshold,
        max_attempts=run.max_attempts,
        extra_data=run.extra_data,
    )
    db.add(new_run)
    db.flush()

    # Add audit log entry
    audit = AuditLog(
        org_id=run.org_id,
        actor_type="SYSTEM",
        actor_id=None,
        action="run.rerun",
        target_type="analysis_run",
        target_id=str(run_id),
        detail={
            "original_run_id": str(run_id),
            "new_run_id": str(new_run.id),
            "trigger_type": "MANUAL_RERUN",
        },
    )
    db.add(audit)
    db.commit()

    return RerunResponse(
        success=True,
        run_id=new_run.id,
        new_status="QUEUED",
        message=f"Run re-enqueued as run #{new_run.run_number}",
    )


@router.get("/repositories", response_model=list[RepositorySummary])
async def list_repositories(
    db: Session = Depends(get_db),  # noqa: B008
) -> list[RepositorySummary]:
    """List repositories with their gate config and run stats."""
    stmt = (
        select(
            Repository,
            func.count(AnalysisRun.id).label("total_runs"),
            func.avg(AnalysisRun.trust_score).label("avg_trust"),
        )
        .outerjoin(AnalysisRun, AnalysisRun.repository_id == Repository.id)
        .where(Repository.removed_at.is_(None))
        .group_by(Repository.id)
        .order_by(Repository.full_name)
    )

    results = db.execute(stmt).all()

    return [
        RepositorySummary(
            id=repo.id,
            full_name=repo.full_name,
            is_enabled=repo.is_enabled,
            gate_threshold=repo.trust_threshold,
            gate_mode=repo.gate_mode.value,
            total_runs=total_runs,
            average_trust_score=float(avg_trust) if avg_trust else None,
        )
        for repo, total_runs, avg_trust in results
    ]
