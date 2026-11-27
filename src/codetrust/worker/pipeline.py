"""Verification Pipeline for CodeTrust.

Orchestrates the complete analysis pipeline:
- Static scanning (semgrep, bandit)
- LLM triage of findings
- Test generation
- Mutation testing
- Sandbox execution (tests + probes)
- Trust scoring
- Reporting
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import structlog
from ct_agent.protocol import ResourceLimits, SandboxRequest, SandboxResult
from sqlalchemy.orm import Session

from codetrust.config import get_settings
from codetrust.db.models.base import AnalysisStatus
from codetrust.github.client import CheckRunUpdate, GitHubAppClient
from codetrust.llm import (
    LLMError,
    ProbeRequest,
    apply_triage_verdicts,
    generate_tests_for_target,
    synthesize_probe,
    triage_findings,
)
from codetrust.llm.protocol import LLMValidationError
from codetrust.llm.testgen import TargetFunction
from codetrust.llm.testgen import _build_context_bundle as build_cb
from codetrust.reporting import FindingAnnotation, build_check_run_output, build_finding_annotations
from codetrust.sandbox.runner import SandboxError, SandboxRunner, SandboxTimeoutError
from codetrust.scoring import (
    TrustScoreResult,
    calculate_trust_score,
)
from codetrust.static_analysis.normalizer import (
    DetectionMode,
    FindingCategory,
    FindingSource,
    RawFinding,
    Severity,
)

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class PipelineContext:
    """Context passed through pipeline phases."""

    session: Session
    run_id: UUID
    installation_id: int
    owner: str
    repo_name: str
    pr_id: UUID
    head_sha: str
    base_sha: str
    workspace_path: Path
    changed_files: list[str]
    extra_data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class PipelineResult:
    """Result of the verification pipeline."""

    trust_score_result: TrustScoreResult
    annotations: list[FindingAnnotation]
    check_run_output_title: str
    check_run_output_summary: str
    check_run_output_text: str
    conclusion: str  # "success", "failure", "neutral"


class PipelineError(Exception):
    """Raised when pipeline execution fails."""

    pass


async def execute_verification_pipeline(
    *,
    session: Session,
    run_id: UUID,
    installation_id: int,
    owner: str,
    repo_name: str,
    pr_id: UUID,
    head_sha: str,
    base_sha: str,
    workspace_path: Path,
    changed_files: list[str],
    extra_data: dict[str, Any],
    github_client: GitHubAppClient,
    check_run_id: int | None,
) -> PipelineResult:
    """Execute the complete verification pipeline.

    Args:
        session: Database session
        run_id: Analysis run ID
        installation_id: GitHub installation ID
        owner: Repository owner
        repo_name: Repository name
        pr_id: Pull request ID
        head_sha: PR head commit SHA
        base_sha: PR base commit SHA
        workspace_path: Path to cloned repository
        changed_files: List of changed file paths
        extra_data: Additional data from previous phases
        github_client: GitHub client for check run updates
        check_run_id: Check run ID (if already created)

    Returns:
        PipelineResult with trust score, annotations, and check run output
    """
    settings = get_settings()
    ctx = PipelineContext(
        session=session,
        run_id=run_id,
        installation_id=installation_id,
        owner=owner,
        repo_name=repo_name,
        pr_id=pr_id,
        head_sha=head_sha,
        base_sha=base_sha,
        workspace_path=workspace_path,
        changed_files=changed_files,
        extra_data=extra_data,
    )

    sandbox_runner = SandboxRunner()

    # Track which phases completed for scoring
    phases_completed = {
        "static_scanning_done": False,
        "mutation_testing_done": False,
        "sandbox_executing_done": False,
        "dependency_scanning_done": False,
    }

    # Phase results storage
    static_findings: list[dict[str, Any]] = []
    triaged_findings: list[dict[str, Any]] = []
    probe_results: list[dict[str, Any]] = []
    sandbox_outcome: str | None = None
    tests_run = 0
    tests_passed = 0
    tests_failed = 0
    coverage = 0.0
    mutation_score: float | None = None
    mutants_killed = 0
    mutants_total = 0
    dep_findings: list[dict[str, Any]] = []

    # Helper to update check run phase
    async def update_phase(phase: AnalysisStatus, summary: str) -> None:
        if check_run_id:
            await github_client.update_check_run(
                installation_id=installation_id,
                owner=owner,
                repo=repo_name,
                check_run_id=check_run_id,
                update=CheckRunUpdate(
                    title=f"CodeTrust Analysis - {phase.value}",
                    summary=summary,
                ),
            )

    # Run all phases
    static_findings = await _run_phase_static_scanning(
        sandbox_runner, ctx, phases_completed, update_phase, run_id
    )
    triaged_findings = await _run_phase_triage(ctx, static_findings, sandbox_runner, update_phase, run_id)
    probe_results = await _run_phase_probe_synthesis(
        ctx, triaged_findings, sandbox_runner, update_phase, run_id
    )
    test_modules = await _run_phase_test_generation(
        ctx, triaged_findings, sandbox_runner, update_phase, run_id
    )
    mutation_score, mutants_killed, mutants_total = await _run_phase_mutation_testing(
        _MutationTestingParams(
            sandbox_runner=sandbox_runner,
            ctx=ctx,
            test_modules=test_modules,
            phases_completed=phases_completed,
            update_phase=update_phase,
            run_id=run_id,
        )
    )
    sandbox_outcome, tests_run, tests_passed, tests_failed, coverage = await _run_phase_sandbox_execution(
        _SandboxExecutionParams(
            sandbox_runner=sandbox_runner,
            ctx=ctx,
            triaged_findings=triaged_findings,
            probe_results=probe_results,
            test_modules=test_modules,
            phases_completed=phases_completed,
            update_phase=update_phase,
            run_id=run_id,
        )
    )
    dep_findings = await _run_phase_dependency_scanning(
        sandbox_runner, ctx, phases_completed, update_phase, run_id
    )

    # ============================================================
    # PHASE 7: Trust Scoring
    # ============================================================
    await update_phase(AnalysisStatus.SCORING, "Computing trust score...")
    logger.info("phase_scoring", run_id=str(run_id))

    trust_score_result = calculate_trust_score(
        static_findings=triaged_findings,
        tests_run=tests_run,
        tests_passed=tests_passed,
        tests_failed=tests_failed,
        coverage=coverage,
        mutation_score=mutation_score,
        mutants_killed=mutants_killed,
        mutants_total=mutants_total,
        probe_results=probe_results,
        sandbox_outcome=sandbox_outcome,
        dep_findings=dep_findings,
        **phases_completed,
    )

    # ============================================================
    # PHASE 8: Reporting
    # ============================================================
    await update_phase(AnalysisStatus.REPORTING, "Preparing report...")
    logger.info("phase_reporting", run_id=str(run_id))

    # Build annotations from triaged findings
    annotations = build_finding_annotations(triaged_findings)

    # Get engine/rubric/scoring versions
    engine_version = settings.engine_version
    rubric_version = settings.rubric_version
    scoring_version = settings.scoring_version
    gate_threshold = settings.gate_threshold
    gate_mode = settings.gate_mode

    check_run_output = build_check_run_output(
        trust_score_result=trust_score_result,
        engine_version=engine_version,
        rubric_version=rubric_version,
        scoring_version=scoring_version,
        gate_threshold=gate_threshold,
        gate_mode=gate_mode,
        annotations=annotations,
    )

    # Determine conclusion based on gate
    conclusion = "success"
    if gate_threshold is not None:
        if gate_mode == "LOWER_BOUND":
            passed = trust_score_result.score_lower >= gate_threshold
        else:
            passed = trust_score_result.trust_score >= gate_threshold
        conclusion = "success" if passed else "failure"

    return PipelineResult(
        trust_score_result=trust_score_result,
        annotations=annotations,
        check_run_output_title=check_run_output.title,
        check_run_output_summary=check_run_output.summary,
        check_run_output_text=check_run_output.text or "",
        conclusion=conclusion,
    )


# ============================================================
# Phase Helper Functions
# ============================================================


async def _run_phase_static_scanning(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
    phases_completed: dict[str, bool],
    update_phase: Any,
    run_id: UUID,
) -> list[dict[str, Any]]:
    """Phase 1: Static Scanning."""
    await update_phase(AnalysisStatus.STATIC_SCANNING, "Running static analysis...")
    logger.info("phase_static_scanning", run_id=str(run_id))

    try:
        static_result = await _run_static_scanning(sandbox_runner, ctx)
        findings: list[dict[str, Any]] = static_result.get("findings", [])
        phases_completed["static_scanning_done"] = True
        logger.info("static_scanning_complete", run_id=str(run_id), findings_count=len(findings))
        return findings
    except (SandboxError, SandboxTimeoutError, Exception) as e:
        logger.error("static_scanning_failed", run_id=str(run_id), error=str(e))
        return []


async def _run_phase_triage(
    ctx: PipelineContext,
    static_findings: list[dict[str, Any]],
    sandbox_runner: SandboxRunner,
    update_phase: Any,
    run_id: UUID,
) -> list[dict[str, Any]]:
    """Phase 2: LLM Triage."""
    if not static_findings:
        return []

    # Convert dict findings to RawFinding objects for LLM triage
    raw_findings = [_dict_to_raw_finding(f) for f in static_findings]

    await update_phase(AnalysisStatus.TRIAGING, "Triaging findings with LLM...")
    logger.info("phase_triaging", run_id=str(run_id), findings_count=len(raw_findings))

    try:
        triaged = await _run_triage_phase(ctx, raw_findings, sandbox_runner)
        logger.info("triaging_complete", run_id=str(run_id), triaged_count=len(triaged))
        return triaged
    except (LLMError, LLMValidationError, Exception) as e:
        logger.warning("triaging_failed_fallback_to_raw", run_id=str(run_id), error=str(e))
        # Fallback: use raw findings without triage
        return [
            {
                "rule_id": f.get("rule_id", ""),
                "cwe_ids": list(f.get("cwe_ids", [])),
                "severity": f.get("severity", "INFO"),
                "mode": f.get("mode", "PATTERN"),
                "file_path": f.get("file_path", ""),
                "line_start": f.get("line_start", 1),
                "line_end": f.get("line_end", 1),
                "function_qualname": f.get("function_qualname"),
                "message": f.get("message", ""),
                "snippet": f.get("snippet", ""),
                "tool_confidence": f.get("tool_confidence"),
                "category": f.get("category", "OTHER"),
                "source": f.get("source", "SEMGREP"),
                "verified": False,
                "llm_verdict": None,
                "confidence": None,
            }
            for f in static_findings
        ]


async def _run_phase_probe_synthesis(
    ctx: PipelineContext,
    triaged_findings: list[dict[str, Any]],
    sandbox_runner: SandboxRunner,
    update_phase: Any,
    run_id: UUID,
) -> list[dict[str, Any]]:
    """Phase 3: Probe Synthesis for HIGH/CRITICAL findings."""
    high_findings = [f for f in triaged_findings if f.get("severity", "").upper() in ("HIGH", "CRITICAL")]
    if not high_findings:
        return []

    msg = f"Synthesizing exploit probes for {len(high_findings)} high-severity findings..."
    await update_phase(AnalysisStatus.TRIAGING, msg)
    logger.info("phase_probe_synthesis", run_id=str(run_id), high_findings=len(high_findings))

    try:
        probes = await _run_probe_synthesis(ctx, high_findings, sandbox_runner)
        logger.info("probe_synthesis_complete", run_id=str(run_id), probes_generated=len(probes))
        return probes
    except (LLMError, LLMValidationError, Exception) as e:
        logger.warning("probe_synthesis_failed", run_id=str(run_id), error=str(e))
        return []


async def _run_phase_test_generation(
    ctx: PipelineContext,
    triaged_findings: list[dict[str, Any]],
    sandbox_runner: SandboxRunner,
    update_phase: Any,
    run_id: UUID,
) -> list[str]:
    """Phase 4: Test Generation."""
    await update_phase(AnalysisStatus.GENERATING_TESTS, "Generating verification tests...")
    logger.info("phase_generating_tests", run_id=str(run_id))

    try:
        modules = await _run_test_generation(ctx, triaged_findings, sandbox_runner)
        logger.info("test_generation_complete", run_id=str(run_id), modules_generated=len(modules))
        return modules
    except (LLMError, LLMValidationError, Exception) as e:
        logger.warning("test_generation_failed", run_id=str(run_id), error=str(e))
        return []


@dataclass(frozen=True, slots=True)
class _MutationTestingParams:
    sandbox_runner: SandboxRunner
    ctx: PipelineContext
    test_modules: list[str]
    phases_completed: dict[str, bool]
    update_phase: Any
    run_id: UUID


async def _run_phase_mutation_testing(
    params: _MutationTestingParams,
) -> tuple[float | None, int, int]:
    """Phase 5: Mutation Testing."""
    if not params.test_modules:
        return None, 0, 0

    await params.update_phase(AnalysisStatus.MUTATION_TESTING, "Running mutation tests...")
    logger.info("phase_mutation_testing", run_id=str(params.run_id))

    try:
        result = await _run_mutation_testing(params.sandbox_runner, params.ctx, params.test_modules)
        mutation_score = result.get("mutation_score")
        mutants_killed = result.get("mutants_killed", 0)
        mutants_total = result.get("mutants_total", 0)
        params.phases_completed["mutation_testing_done"] = True
        logger.info("mutation_testing_complete", run_id=str(params.run_id), mutation_score=mutation_score)
        return mutation_score, mutants_killed, mutants_total
    except (SandboxError, SandboxTimeoutError, Exception) as e:
        logger.warning("mutation_testing_failed", run_id=str(params.run_id), error=str(e))
        return None, 0, 0


@dataclass(frozen=True, slots=True)
class _SandboxExecutionParams:
    sandbox_runner: SandboxRunner
    ctx: PipelineContext
    triaged_findings: list[dict[str, Any]]
    probe_results: list[dict[str, Any]]
    test_modules: list[str]
    phases_completed: dict[str, bool]
    update_phase: Any
    run_id: UUID


async def _run_phase_sandbox_execution(
    params: _SandboxExecutionParams,
) -> tuple[str | None, int, int, int, float]:
    """Phase 6: Sandbox Execution (tests + probes)."""
    await params.update_phase(AnalysisStatus.SANDBOX_EXECUTING, "Executing tests and probes in sandbox...")
    logger.info("phase_sandbox_executing", run_id=str(params.run_id))

    try:
        result = await _run_sandbox_execution(
            params.sandbox_runner,
            params.ctx,
            params.triaged_findings,
            params.probe_results,
            params.test_modules,
        )
        outcome = result.outcome
        tests_run = result.result.get("tests_run", 0) if result.result else 0
        tests_passed = result.result.get("tests_passed", 0) if result.result else 0
        tests_failed = result.result.get("tests_failed", 0) if result.result else 0
        coverage = result.result.get("coverage", 0.0) if result.result else 0.0
        params.phases_completed["sandbox_executing_done"] = True
        logger.info("sandbox_execution_complete", run_id=str(params.run_id), outcome=outcome)
        return outcome, tests_run, tests_passed, tests_failed, coverage
    except (SandboxError, SandboxTimeoutError, Exception) as e:
        logger.error("sandbox_execution_failed", run_id=str(params.run_id), error=str(e))
        return "ERROR", 0, 0, 0, 0.0


async def _run_phase_dependency_scanning(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
    phases_completed: dict[str, bool],
    update_phase: Any,
    run_id: UUID,
) -> list[dict[str, Any]]:
    """Phase 7: Dependency Scanning."""
    await update_phase(AnalysisStatus.SCORING, "Scanning dependencies...")
    logger.info("phase_dependency_scanning", run_id=str(run_id))

    try:
        findings = await _run_dependency_scanning(sandbox_runner, ctx)
        phases_completed["dependency_scanning_done"] = True
        logger.info("dependency_scanning_complete", run_id=str(run_id), findings_count=len(findings))
        return findings
    except (SandboxError, SandboxTimeoutError, Exception) as e:
        logger.warning("dependency_scanning_failed", run_id=str(run_id), error=str(e))
        return []


# ============================================================
# Phase Implementation Functions
# ============================================================


async def _run_static_scanning(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
) -> dict[str, Any]:
    """Run static analysis (semgrep, bandit) in sandbox."""
    request = SandboxRequest(
        op="scan",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload={"changed_files": ctx.changed_files},
        timeout_s=180,
        limits=ResourceLimits(
            cpus=1.5,
            memory_mb=1024,
            pids=256,
            tmp_mb=512,
            nofile=1024,
            fsize_mb=64,
        ),
        purpose="Static code analysis",
    )

    result = await sandbox_runner.run(request, ctx.workspace_path)
    if result.result:
        return result.result
    return {"findings": [], "summary": {}}


async def _run_triage_phase(
    ctx: PipelineContext,
    static_findings: list[RawFinding],
    sandbox_runner: SandboxRunner,
) -> list[dict[str, Any]]:
    """Run LLM triage on static findings."""
    # Get function sources for findings that have function_qualname
    function_sources = await _fetch_function_sources(sandbox_runner, ctx, static_findings)

    # Run triage
    verdicts = await triage_findings(
        findings=static_findings,
        function_sources=function_sources,
        max_findings_per_call=5,
        budget_tokens=6000,
    )

    # Apply verdicts to findings
    triaged = apply_triage_verdicts(static_findings, verdicts)

    # Convert to dict format for scoring
    triaged_dicts = []
    verdict_map = {v.finding_fingerprint: v for v in verdicts}

    for finding in triaged:
        fingerprint = _compute_fingerprint(finding)
        verdict = verdict_map.get(fingerprint)

        d = {
            "rule_id": finding.rule_id,
            "cwe_ids": list(finding.cwe_ids),
            "severity": finding.severity.value,
            "mode": finding.mode.value,
            "file_path": finding.file_path,
            "line_start": finding.line_start,
            "line_end": finding.line_end,
            "function_qualname": finding.function_qualname,
            "message": finding.message,
            "snippet": finding.snippet,
            "tool_confidence": finding.tool_confidence,
            "category": finding.category.value,
            "source": finding.source.value,
            "verified": verdict.verdict == "TRUE_POSITIVE" if verdict else False,
            "llm_verdict": verdict.verdict if verdict else None,
            "confidence": verdict.confidence if verdict else None,
        }
        triaged_dicts.append(d)

    return triaged_dicts


def _dict_to_raw_finding(f: dict[str, Any]) -> RawFinding:
    """Convert a finding dict to a RawFinding object."""
    return RawFinding(
        source=FindingSource(f.get("source", "SEMGREP")),
        rule_id=f.get("rule_id", ""),
        cwe_ids=tuple(f.get("cwe_ids", [])),
        mode=DetectionMode(f.get("mode", "PATTERN")),
        severity=Severity(f.get("severity", "INFO")),
        tool_confidence=f.get("tool_confidence"),
        category=FindingCategory(f.get("category", "OTHER")),
        file_path=f.get("file_path", ""),
        line_start=f.get("line_start", 1),
        line_end=f.get("line_end", 1),
        function_qualname=f.get("function_qualname"),
        message=f.get("message", ""),
        snippet=f.get("snippet", ""),
    )


async def _fetch_function_sources(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
    findings: list[RawFinding],
) -> dict[str, str]:
    """Fetch full function sources for findings that have function_qualname."""
    function_sources: dict[str, str] = {}

    # Collect unique functions needed
    needed_functions = {}
    for finding in findings:
        if finding.function_qualname:
            key = f"{finding.file_path}::{finding.function_qualname}"
            if key not in needed_functions:
                needed_functions[key] = (finding.file_path, finding.function_qualname)

    if not needed_functions:
        return function_sources

    # Run a sandbox operation to extract function sources
    request = SandboxRequest(
        op="extract-functions",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload={"functions": list(needed_functions.values())},
        timeout_s=60,
        limits=ResourceLimits(
            cpus=1.0,
            memory_mb=512,
            pids=128,
            tmp_mb=256,
            nofile=512,
            fsize_mb=32,
        ),
        purpose="Extract function sources for LLM triage",
    )

    try:
        result = await sandbox_runner.run(request, ctx.workspace_path)
        if result.result and "functions" in result.result:
            function_sources = result.result["functions"]
    except Exception as e:
        logger.warning("function_extraction_failed", error=str(e))

    return function_sources


def _compute_fingerprint(finding: RawFinding) -> str:
    """Compute stable fingerprint for a finding."""
    normalized = " ".join(finding.snippet.split())
    content = f"{finding.rule_id}|{finding.file_path}|{finding.function_qualname or ''}|{normalized}"
    return hashlib.sha256(content.encode()).hexdigest()[:16]


async def _run_probe_synthesis(
    ctx: PipelineContext,
    high_findings: list[dict[str, Any]],
    sandbox_runner: SandboxRunner,
) -> list[dict[str, Any]]:
    """Synthesize exploit probes for high-severity findings."""
    probe_results = []

    for finding in high_findings:
        # Get function source for this finding
        func_sources = await _fetch_function_sources(
            sandbox_runner,
            ctx,
            [
                RawFinding(
                    source=FindingSource(finding.get("source", "SEMGREP")),
                    rule_id=finding["rule_id"],
                    cwe_ids=tuple(finding.get("cwe_ids", [])),
                    mode=DetectionMode(finding.get("mode", "PATTERN")),
                    severity=Severity(finding.get("severity", "HIGH")),
                    tool_confidence=finding.get("tool_confidence"),
                    category=FindingCategory(finding.get("category", "OTHER")),
                    file_path=finding["file_path"],
                    line_start=finding["line_start"],
                    line_end=finding["line_end"],
                    function_qualname=finding.get("function_qualname"),
                    message=finding["message"],
                    snippet=finding["snippet"],
                )
            ],
        )

        func_key = f"{finding['file_path']}::{finding.get('function_qualname', '')}"
        target_function_source = func_sources.get(func_key, finding["snippet"])

        if not target_function_source:
            continue

        try:
            request = ProbeRequest(
                finding=RawFinding(
                    source=FindingSource(finding.get("source", "SEMGREP")),
                    rule_id=finding["rule_id"],
                    cwe_ids=tuple(finding.get("cwe_ids", [])),
                    mode=DetectionMode(finding.get("mode", "PATTERN")),
                    severity=Severity(finding.get("severity", "HIGH")),
                    tool_confidence=finding.get("tool_confidence"),
                    category=FindingCategory(finding.get("category", "OTHER")),
                    file_path=finding["file_path"],
                    line_start=finding["line_start"],
                    line_end=finding["line_end"],
                    function_qualname=finding.get("function_qualname"),
                    message=finding["message"],
                    snippet=finding["snippet"],
                ),
                target_function_source=target_function_source,
                diff_context=None,
                reproduction_count=3,
            )

            probe_result = await synthesize_probe(request, budget_tokens=6000)
            probe_results.append(
                {
                    "probe_script": probe_result.probe_script,
                    "cwe_class": probe_result.cwe_class,
                    "expected_outcome": probe_result.expected_outcome,
                    "finding_rule_id": finding["rule_id"],
                    "finding_file": finding["file_path"],
                }
            )
        except Exception as e:
            logger.warning("probe_synthesis_failed_for_finding", rule_id=finding["rule_id"], error=str(e))

    return probe_results


async def _run_test_generation(
    ctx: PipelineContext,
    triaged_findings: list[dict[str, Any]],
    sandbox_runner: SandboxRunner,
) -> list[str]:
    """Generate tests for changed functions and findings."""
    test_modules: list[str] = []

    # Get changed functions from workspace
    request = SandboxRequest(
        op="analyze-changes",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload={
            "changed_files": ctx.changed_files,
            "head_sha": ctx.head_sha,
            "base_sha": ctx.base_sha,
        },
        timeout_s=60,
        limits=ResourceLimits(
            cpus=1.0,
            memory_mb=512,
            pids=128,
            tmp_mb=256,
            nofile=512,
            fsize_mb=32,
        ),
        purpose="Analyze changed functions for test generation",
    )

    try:
        result = await sandbox_runner.run(request, ctx.workspace_path)
        if not result.result or "target_functions" not in result.result:
            return test_modules

        target_functions = result.result["target_functions"]

        # Generate tests for each target
        for tf in target_functions[:5]:  # Limit to 5 targets per run
            bundle = _build_context_bundle(tf, ctx, sandbox_runner)
            if not bundle:
                continue

            try:
                generated = await generate_tests_for_target(
                    bundle=bundle,
                    budget_tokens=8000,
                    max_iterations=3,
                    coverage_threshold=0.7,
                )

                # Write generated test module to workspace
                test_file = ctx.workspace_path / f"test_generated_{tf['qualname'].replace('.', '_')}.py"
                test_file.write_text(generated.module_source)
                test_modules.append(str(test_file))

            except Exception as e:
                logger.warning("test_generation_failed_for_target", qualname=tf.get("qualname"), error=str(e))

    except Exception as e:
        logger.warning("change_analysis_failed", error=str(e))

    return test_modules


def _build_context_bundle(tf: dict[str, Any], ctx: PipelineContext, sandbox_runner: SandboxRunner) -> Any:
    """Build ContextBundle for test generation."""
    target = TargetFunction(
        file_path=tf["file_path"],
        qualname=tf["qualname"],
        start_line=tf["start_line"],
        end_line=tf["end_line"],
        source=tf["source"],
        diff_hunks=tf.get("diff_hunks", []),
        changed_lines=tf.get("changed_lines", []),
    )

    # For now, use minimal context - in production would fetch more
    return build_cb(
        target=target,
        class_signature=tf.get("class_signature"),
        imports_and_constants=tf.get("imports_and_constants", ""),
        callees_same_file=tf.get("callees_same_file", []),
        callers_in_repo=tf.get("callers_in_repo", []),
        existing_test_examples=tf.get("existing_test_examples", []),
        uncovered_lines=tf.get("uncovered_lines", []),
        available_fixtures=tf.get("available_fixtures", []),
    )


async def _run_mutation_testing(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
    test_modules: list[str],
) -> dict[str, Any]:
    """Run mutation testing in sandbox."""
    request = SandboxRequest(
        op="mutate",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload={"test_modules": test_modules},
        timeout_s=600,
        limits=ResourceLimits(
            cpus=2.0,
            memory_mb=2048,
            pids=512,
            tmp_mb=1024,
            nofile=1024,
            fsize_mb=64,
        ),
        purpose="Mutation testing",
    )

    result = await sandbox_runner.run(request, ctx.workspace_path)
    if result.result:
        return result.result
    return {"mutation_score": 0.0, "mutants_killed": 0, "mutants_total": 0}


async def _run_sandbox_execution(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
    triaged_findings: list[dict[str, Any]],
    probe_results: list[dict[str, Any]],
    test_modules: list[str],
) -> SandboxResult:
    """Execute tests and probes in sandbox."""
    # Prepare probes for execution
    probes_to_run = []
    for probe in probe_results:
        probes_to_run.append(
            {
                "script": probe["probe_script"],
                "cwe_class": probe["cwe_class"],
                "expected_outcome": probe["expected_outcome"],
            }
        )

    stdin_payload = {
        "test_targets": ctx.extra_data.get("test_targets", []),
        "test_modules": test_modules,
        "probes": probes_to_run,
        "coverage_threshold": 80,
    }

    request = SandboxRequest(
        op="run-tests",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload=stdin_payload,
        timeout_s=300,
        limits=ResourceLimits(
            cpus=1.5,
            memory_mb=1024,
            pids=256,
            tmp_mb=512,
            nofile=1024,
            fsize_mb=64,
        ),
        purpose="Execute generated tests and probes",
    )

    return await sandbox_runner.run(request, ctx.workspace_path, stdin_payload)


async def _run_dependency_scanning(
    sandbox_runner: SandboxRunner,
    ctx: PipelineContext,
) -> list[dict[str, Any]]:
    """Run dependency scanning in sandbox."""
    request = SandboxRequest(
        op="depscan",
        run_id=str(ctx.run_id),
        workspace=str(ctx.workspace_path),
        wheelhouse=None,
        stdin_payload={},
        timeout_s=120,
        limits=ResourceLimits(
            cpus=1.0,
            memory_mb=1024,
            pids=256,
            tmp_mb=512,
            nofile=1024,
            fsize_mb=64,
        ),
        purpose="Dependency vulnerability scanning",
    )

    result = await sandbox_runner.run(request, ctx.workspace_path)
    if result.result and "findings" in result.result:
        return cast("list[dict[str, Any]]", result.result["findings"])
    return []


__all__ = [
    "PipelineContext",
    "PipelineError",
    "PipelineResult",
    "execute_verification_pipeline",
]
