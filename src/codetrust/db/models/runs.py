"""SQLAlchemy models for analysis runs, events, and LLM calls."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from codetrust.db.models.findings import EvidenceArtifact, Finding
    from codetrust.db.models.github import PullRequest, Repository
    from codetrust.db.models.mutation import MutationRun
    from codetrust.db.models.orgs import Organization

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from codetrust.db.models.base import (
    AnalysisStatus,
    Base,
    CheckConclusion,
    DimensionState,
    DynamicMode,
    LLMCAllStatus,
    LLMPurpose,
    ReportStatus,
    RiskTier,
    TimestampMixin,
    TriggerType,
    UUIDMixin,
)


class AnalysisRun(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "analysis_runs"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    pull_request_id: Mapped[UUID] = mapped_column(
        ForeignKey("pull_requests.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_number: Mapped[int] = mapped_column(nullable=False)
    trigger_type: Mapped[TriggerType] = mapped_column(nullable=False)
    triggered_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    head_sha: Mapped[str] = mapped_column(Text, nullable=False)
    base_sha: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Queue / lifecycle
    status: Mapped[AnalysisStatus] = mapped_column(nullable=False, default=AnalysisStatus.QUEUED)
    status_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    failed_phase: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt: Mapped[int] = mapped_column(nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(nullable=False, default=3)
    next_attempt_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    locked_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(nullable=True)
    queued_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)

    # Versions & reproducibility
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    rubric_version: Mapped[str] = mapped_column(Text, nullable=False)
    scoring_version: Mapped[str] = mapped_column(Text, nullable=False)
    sandbox_image_digest: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # Phase execution data (workspace path, changed files, test targets, etc.)
    extra_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # Risk profile
    risk_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    risk_tier: Mapped[RiskTier | None] = mapped_column(nullable=True)
    dynamic_mode: Mapped[DynamicMode | None] = mapped_column(nullable=True)
    risk_profile: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    files_changed: Mapped[int | None] = mapped_column(nullable=True)
    lines_added: Mapped[int | None] = mapped_column(nullable=True)
    lines_removed: Mapped[int | None] = mapped_column(nullable=True)

    # LLM usage
    llm_calls: Mapped[int] = mapped_column(nullable=False, default=0)
    llm_input_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    llm_output_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    llm_cost_usd: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False, default=0)

    # Trust Score
    trust_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    confidence_margin: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_lower: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    score_upper: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    e_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    e_state: Mapped[DimensionState | None] = mapped_column(nullable=True)
    e_coverage: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    m_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    m_state: Mapped[DimensionState | None] = mapped_column(nullable=True)
    m_coverage: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    s_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    s_state: Mapped[DimensionState | None] = mapped_column(nullable=True)
    s_coverage: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    c_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    c_state: Mapped[DimensionState | None] = mapped_column(nullable=True)
    c_coverage: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    d_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    d_state: Mapped[DimensionState | None] = mapped_column(nullable=True)
    d_coverage: Mapped[float | None] = mapped_column(Numeric(4, 3), nullable=True)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    verified_count: Mapped[int] = mapped_column(nullable=False, default=0)
    high_count: Mapped[int] = mapped_column(nullable=False, default=0)
    medium_count: Mapped[int] = mapped_column(nullable=False, default=0)
    low_count: Mapped[int] = mapped_column(nullable=False, default=0)

    # Gate & reporting
    gate_threshold: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    gate_value: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    conclusion: Mapped[CheckConclusion | None] = mapped_column(nullable=True)
    check_run_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    review_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    report_status: Mapped[ReportStatus] = mapped_column(nullable=False, default=ReportStatus.PENDING)
    reported_at: Mapped[datetime | None] = mapped_column(nullable=True)
    checkpoint: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # Relationships
    org: Mapped[Organization] = relationship(backref="analysis_runs")
    repository: Mapped[Repository] = relationship(back_populates="analysis_runs")
    pull_request: Mapped[PullRequest] = relationship(
        back_populates="analysis_runs",
        foreign_keys=[pull_request_id],
    )
    events: Mapped[list[AnalysisRunEvent]] = relationship(back_populates="run", cascade="all, delete-orphan")
    llm_call_records: Mapped[list[LLMCall]] = relationship(back_populates="run", cascade="all, delete-orphan")
    findings: Mapped[list[Finding]] = relationship(back_populates="run", cascade="all, delete-orphan")
    evidence: Mapped[list[EvidenceArtifact]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    mutation_runs: Mapped[list[MutationRun]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("pull_request_id", "run_number", name="uq_run_pr_number"),
        # Queue claim index
        Index("ix_runs_queue", "next_attempt_at", "queued_at", postgresql_where="status = 'QUEUED'"),
        # Reaper index
        Index(
            "ix_runs_active_heartbeat",
            "heartbeat_at",
            postgresql_where="status IN ('CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING','SCORING','REPORTING')",
        ),
        # Supersede lookup
        Index(
            "ix_runs_pr_active",
            "pull_request_id",
            postgresql_where="status IN ('QUEUED','CLONING','TRIAGING','STATIC_SCANNING','GENERATING_TESTS','MUTATION_TESTING','SANDBOX_EXECUTING')",
        ),
        Index("ix_runs_pr", "pull_request_id", "run_number"),
        Index(
            "ix_runs_repo_trend", "repository_id", "finished_at", postgresql_where="trust_score IS NOT NULL"
        ),
        Index("ix_runs_org_queued", "org_id", "queued_at"),
        Index("ix_runs_daily_cap", "repository_id", "queued_at"),
        # One automatic run per (PR, head SHA)
        Index(
            "ux_runs_auto_per_sha",
            "pull_request_id",
            "head_sha",
            unique=True,
            postgresql_where="trigger_type IN ('WEBHOOK_OPENED','WEBHOOK_SYNCHRONIZE','WEBHOOK_REOPENED','WEBHOOK_READY')",
        ),
        Index(
            "ix_runs_risk_profile",
            "risk_profile",
            postgresql_using="gin",
            postgresql_ops={"risk_profile": "jsonb_path_ops"},
        ),
        CheckConstraint("run_number > 0", name="ck_run_number"),
        CheckConstraint("risk_score BETWEEN 0 AND 100", name="ck_run_risk_score"),
        CheckConstraint("attempt >= 0", name="ck_run_attempt"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="ck_run_max_attempts"),
        CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_run_duration"),
        CheckConstraint(
            "head_sha ~ '^[0-9a-f]{40}$'",
            name="ck_run_head_sha",
        ),
        CheckConstraint(
            "base_sha IS NULL OR base_sha ~ '^[0-9a-f]{40}$'",
            name="ck_run_base_sha",
        ),
        CheckConstraint(
            "trust_score BETWEEN 0 AND 100",
            name="ck_run_trust_score",
        ),
        CheckConstraint(
            "confidence_margin BETWEEN 0 AND 100",
            name="ck_run_confidence_margin",
        ),
        CheckConstraint(
            "score_lower BETWEEN 0 AND 100",
            name="ck_run_score_lower",
        ),
        CheckConstraint(
            "score_upper BETWEEN 0 AND 100",
            name="ck_run_score_upper",
        ),
        CheckConstraint(
            "(trust_score IS NULL AND score_lower IS NULL AND score_upper IS NULL AND confidence_margin IS NULL) "
            "OR (trust_score IS NOT NULL AND score_lower IS NOT NULL AND score_upper IS NOT NULL AND confidence_margin IS NOT NULL "
            "AND score_lower <= trust_score AND trust_score <= score_upper)",
            name="ck_run_interval",
        ),
        CheckConstraint(
            "(locked_by IS NULL) = (locked_at IS NULL)",
            name="ck_run_lock_pair",
        ),
        CheckConstraint(
            "jsonb_typeof(risk_profile) = 'object' AND jsonb_typeof(score_breakdown) = 'object' "
            "AND jsonb_typeof(checkpoint) = 'object' AND jsonb_typeof(config_snapshot) = 'object'",
            name="ck_run_jsonb_obj",
        ),
        CheckConstraint(
            "status NOT IN ('COMPLETED','PARTIAL_COMPLETED','FAILED','TIMED_OUT','CANCELLED') OR finished_at IS NOT NULL",
            name="ck_run_terminal_finished",
        ),
        CheckConstraint("llm_calls >= 0", name="ck_run_llm_calls"),
        CheckConstraint("llm_input_tokens >= 0", name="ck_run_llm_input"),
        CheckConstraint("llm_output_tokens >= 0", name="ck_run_llm_output"),
        CheckConstraint("llm_cost_usd >= 0", name="ck_run_llm_cost"),
        CheckConstraint("verified_count >= 0", name="ck_run_verified"),
        CheckConstraint("high_count >= 0", name="ck_run_high"),
        CheckConstraint("medium_count >= 0", name="ck_run_medium"),
        CheckConstraint("low_count >= 0", name="ck_run_low"),
        CheckConstraint("gate_threshold BETWEEN 0 AND 100", name="ck_run_gate_threshold"),
        CheckConstraint("gate_value BETWEEN 0 AND 100", name="ck_run_gate_value"),
        CheckConstraint("e_score BETWEEN 0 AND 100", name="ck_run_e_score"),
        CheckConstraint("m_score BETWEEN 0 AND 100", name="ck_run_m_score"),
        CheckConstraint("s_score BETWEEN 0 AND 100", name="ck_run_s_score"),
        CheckConstraint("c_score BETWEEN 0 AND 100", name="ck_run_c_score"),
        CheckConstraint("d_score BETWEEN 0 AND 100", name="ck_run_d_score"),
        CheckConstraint("e_coverage BETWEEN 0 AND 1", name="ck_run_e_cov"),
        CheckConstraint("m_coverage BETWEEN 0 AND 1", name="ck_run_m_cov"),
        CheckConstraint("s_coverage BETWEEN 0 AND 1", name="ck_run_s_cov"),
        CheckConstraint("c_coverage BETWEEN 0 AND 1", name="ck_run_c_cov"),
        CheckConstraint("d_coverage BETWEEN 0 AND 1", name="ck_run_d_cov"),
        CheckConstraint("files_changed >= 0", name="ck_run_files"),
        CheckConstraint("lines_added >= 0", name="ck_run_added"),
        CheckConstraint("lines_removed >= 0", name="ck_run_removed"),
    )


class AnalysisRunEvent(Base):
    __tablename__ = "analysis_run_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    occurred_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)
    from_status: Mapped[AnalysisStatus | None] = mapped_column(
        Enum(AnalysisStatus, name="analysis_status", native_enum=True, create_constraint=True),
        nullable=True,
    )
    to_status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, name="analysis_status", native_enum=True, create_constraint=True),
        nullable=False,
    )
    worker_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    # Relationships
    run: Mapped[AnalysisRun] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_events_run", "analysis_run_id", "id"),
        CheckConstraint("jsonb_typeof(detail) = 'object'", name="ck_event_detail_obj"),
    )


class LLMCall(Base, UUIDMixin):
    __tablename__ = "llm_calls"

    org_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    analysis_run_id: Mapped[UUID] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    purpose: Mapped[LLMPurpose] = mapped_column(nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_template_id: Mapped[str] = mapped_column(Text, nullable=False)
    prompt_sha256: Mapped[str] = mapped_column(Text, nullable=False)  # char(64)
    input_tokens: Mapped[int] = mapped_column(nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Numeric(10, 5), nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(nullable=True)
    status: Mapped[LLMCAllStatus] = mapped_column(nullable=False)
    retry_index: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=datetime.utcnow)

    # Relationships
    run: Mapped[AnalysisRun] = relationship(back_populates="llm_call_records")

    __table_args__ = (
        Index("ix_llm_calls_run", "analysis_run_id", "created_at"),
        CheckConstraint("input_tokens >= 0", name="ck_llm_input"),
        CheckConstraint("output_tokens >= 0", name="ck_llm_output"),
        CheckConstraint("cost_usd >= 0", name="ck_llm_cost"),
        CheckConstraint("retry_index >= 0", name="ck_llm_retry"),
    )
