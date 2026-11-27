"""Trust Score Engine for CodeTrust.

Implements the 0-100 weighted Trust Score calculation and confidence interval logic
per the architecture spec. Accounts for:
- Static analysis findings after LLM triage
- Test pass rates / coverage
- Mutation score
- Sandbox / exploit probe evidence
- Penalties / uncertainty widening when checks are skipped, unsupported, or time out

Dimensions (weights sum to 100):
- E: Exploitability (25%) - Can the vulnerability be exploited? Probe evidence, sandbox results
- M: Mutability (20%) - Can the code be changed safely? Mutation testing, test coverage
- S: Security (25%) - Static findings severity after triage
- C: Correctness (20%) - Test pass rates, functional correctness
- D: Dependencies (10%) - Supply chain / dependency risks
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from codetrust.db.models.base import DimensionState


class TrustScoreError(Exception):
    """Raised when trust score calculation fails."""

    pass


@dataclass(frozen=True, slots=True)
class DimensionScore:
    """Score for a single dimension with metadata."""

    score: float  # 0-100
    coverage: float  # 0.0-1.0
    state: DimensionState
    details: dict[str, Any]


@dataclass(frozen=True, slots=True)
class TrustScoreResult:
    """Complete trust score result with confidence interval."""

    trust_score: int  # 0-100
    confidence_margin: int  # ±margin for confidence interval
    score_lower: int  # lower bound
    score_upper: int  # upper bound
    dimensions: dict[str, DimensionScore]  # E, M, S, C, D
    breakdown: dict[str, Any]  # detailed breakdown for reporting
    verified_count: int
    high_count: int
    medium_count: int
    low_count: int


# Dimension weights (must sum to 100)
DIMENSION_WEIGHTS = {
    "E": 25,  # Exploitability
    "M": 20,  # Mutability
    "S": 25,  # Security
    "C": 20,  # Correctness
    "D": 10,  # Dependencies
}

# Base scores for different states
STATE_BASE_SCORES = {
    DimensionState.EVALUATED: 0,  # Will be calculated from evidence
    DimensionState.NOT_APPLICABLE: 100,  # No risk in this dimension
    DimensionState.UNAVAILABLE: 50,  # Unknown risk - middle ground with penalty
}

# Uncertainty margins per state (added to confidence_margin)
STATE_UNCERTAINTY = {
    DimensionState.EVALUATED: 0,
    DimensionState.NOT_APPLICABLE: 0,
    DimensionState.UNAVAILABLE: 15,  # High uncertainty when checks unavailable
}

# Thresholds for scoring calculations
LOW_PASS_RATE_THRESHOLD = 0.5
MODERATE_PASS_RATE_THRESHOLD = 0.8
HIGH_COVERAGE_THRESHOLD = 0.8
LOW_COVERAGE_THRESHOLD = 0.4
LOW_CONFIDENCE_THRESHOLD = 0.85
CONFIDENCE_MARGIN_LOW_COVERAGE = 5
CONFIDENCE_MARGIN_MODERATE_COVERAGE = 2
MAX_CONFIDENCE_MARGIN = 30


def calculate_trust_score(
    *,
    # Static findings after LLM triage
    static_findings: list[dict[str, Any]] | None = None,
    # Test execution results
    tests_run: int = 0,
    tests_passed: int = 0,
    tests_failed: int = 0,
    coverage: float = 0.0,
    # Mutation testing results
    mutation_score: float | None = None,
    mutants_killed: int = 0,
    mutants_total: int = 0,
    # Sandbox / probe evidence
    probe_results: list[dict[str, Any]] | None = None,
    sandbox_outcome: str | None = None,
    # Dependency findings
    dep_findings: list[dict[str, Any]] | None = None,
    # Phase availability flags
    static_scanning_done: bool = True,
    mutation_testing_done: bool = True,
    sandbox_executing_done: bool = True,
    dependency_scanning_done: bool = True,
) -> TrustScoreResult:
    """Calculate the complete Trust Score with confidence interval.

    Args:
        static_findings: List of findings after LLM triage (with severity, mode, etc.)
        tests_run: Total number of tests executed
        tests_passed: Number of passing tests
        tests_failed: Number of failing tests
        coverage: Code coverage ratio (0.0-1.0)
        mutation_score: Mutation testing score (0.0-1.0), None if not run
        mutants_killed: Number of killed mutants
        mutants_total: Total number of mutants
        probe_results: List of exploit probe results
        sandbox_outcome: Outcome of sandbox execution ("OK", "TIMEOUT", "ERROR", etc.)
        dep_findings: List of dependency findings
        static_scanning_done: Whether static scanning completed
        mutation_testing_done: Whether mutation testing completed
        sandbox_executing_done: Whether sandbox execution completed
        dependency_scanning_done: Whether dependency scanning completed

    Returns:
        TrustScoreResult with score, confidence interval, and dimension breakdown
    """
    # Calculate each dimension
    dim_E = _calculate_exploitability(
        probe_results=probe_results,
        sandbox_outcome=sandbox_outcome,
        tests_run=tests_run,
        tests_passed=tests_passed,
        available=sandbox_executing_done,
    )

    dim_M = _calculate_mutability(
        mutation_score=mutation_score,
        mutants_killed=mutants_killed,
        mutants_total=mutants_total,
        coverage=coverage,
        available=mutation_testing_done,
    )

    dim_S = _calculate_security(
        static_findings=static_findings,
        available=static_scanning_done,
    )

    dim_C = _calculate_correctness(
        tests_run=tests_run,
        tests_passed=tests_passed,
        tests_failed=tests_failed,
        coverage=coverage,
        available=sandbox_executing_done,
    )

    dim_D = _calculate_dependencies(
        dep_findings=dep_findings,
        available=dependency_scanning_done,
    )

    dimensions = {
        "E": dim_E,
        "M": dim_M,
        "S": dim_S,
        "C": dim_C,
        "D": dim_D,
    }

    # Calculate weighted score
    weighted_sum = sum(dim.score * DIMENSION_WEIGHTS[dim_key] for dim_key, dim in dimensions.items())
    trust_score = round(weighted_sum / 100)

    # Calculate confidence margin
    confidence_margin = _calculate_confidence_margin(dimensions)

    score_lower = max(0, trust_score - confidence_margin)
    score_upper = min(100, trust_score + confidence_margin)

    # Count findings by severity (after triage)
    high_count = 0
    medium_count = 0
    low_count = 0
    verified_count = 0

    if static_findings:
        for f in static_findings:
            severity = f.get("severity", "").upper()
            if severity in {"HIGH", "CRITICAL"}:
                high_count += 1
            elif severity == "MEDIUM":
                medium_count += 1
            elif severity == "LOW":
                low_count += 1

            # Count verified (probe reproduced or confirmed by LLM)
            if f.get("verified", False) or f.get("llm_verdict") == "TRUE_POSITIVE":
                verified_count += 1

    # Build detailed breakdown
    breakdown = _build_breakdown(
        dimensions,
        {
            "tests_run": tests_run,
            "tests_passed": tests_passed,
            "tests_failed": tests_failed,
            "coverage": coverage,
            "mutation_score": mutation_score,
            "mutants_killed": mutants_killed,
            "mutants_total": mutants_total,
            "probe_count": len(probe_results) if probe_results else 0,
            "sandbox_outcome": sandbox_outcome,
            "dep_finding_count": len(dep_findings) if dep_findings else 0,
        },
    )

    return TrustScoreResult(
        trust_score=trust_score,
        confidence_margin=confidence_margin,
        score_lower=score_lower,
        score_upper=score_upper,
        dimensions=dimensions,
        breakdown=breakdown,
        verified_count=verified_count,
        high_count=high_count,
        medium_count=medium_count,
        low_count=low_count,
    )


def _calculate_exploitability(
    *,
    probe_results: list[dict[str, Any]] | None,
    sandbox_outcome: str | None,
    tests_run: int,
    tests_passed: int,
    available: bool,
) -> DimensionScore:
    """Calculate Exploitability (E) dimension.

    Based on:
    - Exploit probe synthesis & reproduction (primary)
    - Sandbox execution outcome
    - Test pass rate as proxy for exploitability surface
    """
    if not available:
        return DimensionScore(
            score=STATE_BASE_SCORES[DimensionState.UNAVAILABLE],
            coverage=0.0,
            state=DimensionState.UNAVAILABLE,
            details={"reason": "Sandbox execution not available or timed out"},
        )

    # Start with base score
    score = 100.0  # Assume safe, reduce based on evidence

    details: dict[str, Any] = {"factors": []}

    # Probe evidence (most important)
    if probe_results:
        reproduced = sum(1 for p in probe_results if p.get("reproduced", False))
        total_probes = len(probe_results)
        if total_probes > 0:
            probe_ratio = reproduced / total_probes
            # Each reproduced probe reduces score significantly
            penalty = probe_ratio * 40
            score -= penalty
            details["factors"].append(
                f"Exploit probes: {reproduced}/{total_probes} reproduced (-{penalty:.0f})"
            )
            details["probes_reproduced"] = reproduced
            details["probes_total"] = total_probes

    # Sandbox outcome
    if sandbox_outcome:
        if sandbox_outcome == "OK":
            details["factors"].append("Sandbox execution: OK")
        elif sandbox_outcome == "TIMEOUT":
            score -= 10
            details["factors"].append("Sandbox execution: TIMEOUT (-10)")
        elif sandbox_outcome in ("ERROR", "OOM_KILLED", "SANDBOX_ERROR"):
            score -= 15
            details["factors"].append(f"Sandbox execution: {sandbox_outcome} (-15)")
        else:
            score -= 5
            details["factors"].append(f"Sandbox execution: {sandbox_outcome} (-5)")

    # Test pass rate as additional signal
    if tests_run > 0:
        pass_rate = tests_passed / tests_run
        if pass_rate < LOW_PASS_RATE_THRESHOLD:
            score -= 10
            details["factors"].append(f"Low test pass rate: {pass_rate:.1%} (-10)")
        elif pass_rate < MODERATE_PASS_RATE_THRESHOLD:
            score -= 5
            details["factors"].append(f"Moderate test pass rate: {pass_rate:.1%} (-5)")

    # Coverage indicates attack surface visibility
    coverage = min(1.0, max(0.0, tests_run / max(1, tests_run + 5)))  # heuristic
    score = max(0, score)

    return DimensionScore(
        score=round(score, 1),
        coverage=coverage,
        state=DimensionState.EVALUATED,
        details=details,
    )


def _calculate_mutability(
    *,
    mutation_score: float | None,
    mutants_killed: int,
    mutants_total: int,
    coverage: float,
    available: bool,
) -> DimensionScore:
    """Calculate Mutability (M) dimension.

    Based on:
    - Mutation score (primary)
    - Test coverage (secondary)
    """
    if not available:
        return DimensionScore(
            score=STATE_BASE_SCORES[DimensionState.UNAVAILABLE],
            coverage=0.0,
            state=DimensionState.UNAVAILABLE,
            details={"reason": "Mutation testing not available or timed out"},
        )

    score = 100.0
    details: dict[str, Any] = {"factors": []}

    # Mutation score (primary)
    if mutation_score is not None:
        # mutation_score is 0-1, higher is better (more mutants killed)
        # Invert: lower mutation score = higher risk = lower trust
        score = mutation_score * 100
        details["factors"].append(f"Mutation score: {mutation_score:.1%} -> {score:.0f}")
        details["mutation_score"] = mutation_score
    elif mutants_total > 0:
        # Calculate from raw counts
        calc_score = (mutants_killed / mutants_total) * 100
        score = calc_score
        details["factors"].append(f"Mutants killed: {mutants_killed}/{mutants_total} -> {score:.0f}")
        details["mutation_score"] = mutants_killed / mutants_total
    else:
        # No mutation testing done but available - use coverage as proxy
        score = coverage * 80  # Max 80 without mutation testing
        details["factors"].append(f"No mutation testing, using coverage proxy: {coverage:.1%} -> {score:.0f}")

    # Coverage bonus/penalty
    if coverage >= HIGH_COVERAGE_THRESHOLD:
        score = min(100, score + 5)
        details["factors"].append(f"High coverage bonus: {coverage:.1%} (+5)")
    elif coverage < LOW_COVERAGE_THRESHOLD:
        score = max(0, score - 10)
        details["factors"].append(f"Low coverage penalty: {coverage:.1%} (-10)")

    score = max(0, min(100, score))

    return DimensionScore(
        score=round(score, 1),
        coverage=coverage,
        state=DimensionState.EVALUATED,
        details=details,
    )


def _calculate_security(
    *,
    static_findings: list[dict[str, Any]] | None,
    available: bool,
) -> DimensionScore:
    """Calculate Security (S) dimension.

    Based on static analysis findings after LLM triage.
    Severity weights: CRITICAL=40, HIGH=25, MEDIUM=10, LOW=3, INFO=1
    """
    if not available:
        return DimensionScore(
            score=STATE_BASE_SCORES[DimensionState.UNAVAILABLE],
            coverage=0.0,
            state=DimensionState.UNAVAILABLE,
            details={"reason": "Static scanning not available or timed out"},
        )

    # Start with perfect score
    score = 100.0
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}
    details: dict[str, Any] = {"factors": [], "counts": counts}

    if not static_findings:
        details["factors"].append("No static findings")
        return DimensionScore(
            score=100.0,
            coverage=1.0,
            state=DimensionState.EVALUATED,
            details=details,
        )

    # Severity penalties
    SEVERITY_WEIGHTS = {
        "CRITICAL": 40,
        "HIGH": 25,
        "MEDIUM": 10,
        "LOW": 3,
        "INFO": 1,
    }

    total_penalty = 0
    for finding in static_findings:
        severity = finding.get("severity", "INFO").upper()
        # Check if suppressed by LLM triage
        llm_verdict = finding.get("llm_verdict")
        if (
            llm_verdict == "FALSE_POSITIVE"
            and finding.get("confidence", 0) >= LOW_CONFIDENCE_THRESHOLD
            and severity == "LOW"
        ):
            details["factors"].append(f"Suppressed LOW finding: {finding.get('rule_id')}")
            continue

        # Check if TAINT (never demoted per I1)
        mode = finding.get("mode", "").upper()
        if mode == "TAINT" and severity in ("MEDIUM", "HIGH", "CRITICAL"):
            # TAINT findings keep full weight
            penalty = SEVERITY_WEIGHTS.get(severity, 0)
        elif mode == "API_MISUSE" and finding.get("tool_confidence") == "HIGH":
            # Precise API misuse findings keep full weight
            penalty = SEVERITY_WEIGHTS.get(severity, 0)
        else:
            # Normal pattern findings
            penalty = SEVERITY_WEIGHTS.get(severity, 0)

        total_penalty += penalty
        details["counts"][severity] = details["counts"].get(severity, 0) + 1

    # Cap penalty at 90 (minimum score 10)
    total_penalty = min(total_penalty, 90)
    score = max(10, 100 - total_penalty)

    details["factors"].append(f"Total severity penalty: {total_penalty} -> score {score:.0f}")
    details["total_penalty"] = total_penalty

    # Coverage = fraction of code scanned (simplified)
    coverage = 1.0 if static_findings is not None else 0.0

    return DimensionScore(
        score=round(score, 1),
        coverage=coverage,
        state=DimensionState.EVALUATED,
        details=details,
    )


def _calculate_correctness(
    *,
    tests_run: int,
    tests_passed: int,
    tests_failed: int,
    coverage: float,
    available: bool,
) -> DimensionScore:
    """Calculate Correctness (C) dimension.

    Based on test pass rate and coverage.
    """
    if not available:
        return DimensionScore(
            score=STATE_BASE_SCORES[DimensionState.UNAVAILABLE],
            coverage=0.0,
            state=DimensionState.UNAVAILABLE,
            details={"reason": "Sandbox execution not available or timed out"},
        )

    score = 100.0
    details: dict[str, Any] = {"factors": []}

    if tests_run == 0:
        score = 50  # No tests run - unknown correctness
        details["factors"].append("No tests executed (unknown correctness)")
    else:
        pass_rate = tests_passed / tests_run
        score = pass_rate * 100
        details["factors"].append(f"Test pass rate: {pass_rate:.1%} -> {score:.0f}")

        if tests_failed > 0:
            details["factors"].append(f"Failed tests: {tests_failed}")

    # Coverage factor
    if coverage >= HIGH_COVERAGE_THRESHOLD:
        score = min(100, score + 5)
        details["factors"].append(f"High coverage bonus: {coverage:.1%} (+5)")
    elif coverage < LOW_COVERAGE_THRESHOLD:
        score = max(0, score - 10)
        details["factors"].append(f"Low coverage penalty: {coverage:.1%} (-10)")

    score = max(0, min(100, score))

    return DimensionScore(
        score=round(score, 1),
        coverage=coverage,
        state=DimensionState.EVALUATED,
        details=details,
    )


def _calculate_dependencies(
    *,
    dep_findings: list[dict[str, Any]] | None,
    available: bool,
) -> DimensionScore:
    """Calculate Dependencies (D) dimension.

    Based on dependency vulnerability findings.
    """
    if not available:
        return DimensionScore(
            score=STATE_BASE_SCORES[DimensionState.UNAVAILABLE],
            coverage=0.0,
            state=DimensionState.UNAVAILABLE,
            details={"reason": "Dependency scanning not available or timed out"},
        )

    score = 100.0
    details: dict[str, Any] = {"factors": [], "counts": {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}}

    if not dep_findings:
        details["factors"].append("No dependency findings")
        return DimensionScore(
            score=100.0,
            coverage=1.0,
            state=DimensionState.EVALUATED,
            details=details,
        )

    SEVERITY_WEIGHTS = {
        "CRITICAL": 30,
        "HIGH": 20,
        "MEDIUM": 10,
        "LOW": 3,
    }

    total_penalty = 0
    for finding in dep_findings:
        severity = finding.get("severity", "LOW").upper()
        penalty = SEVERITY_WEIGHTS.get(severity, 0)
        total_penalty += penalty
        details["counts"][severity] = details["counts"].get(severity, 0) + 1

    total_penalty = min(total_penalty, 80)
    score = max(20, 100 - total_penalty)

    details["factors"].append(f"Dependency penalty: {total_penalty} -> score {score:.0f}")
    details["total_penalty"] = total_penalty

    return DimensionScore(
        score=round(score, 1),
        coverage=1.0,
        state=DimensionState.EVALUATED,
        details=details,
    )


def _calculate_confidence_margin(dimensions: dict[str, DimensionScore]) -> int:
    """Calculate the confidence margin based on dimension states."""
    margin = 0
    for _, dim in dimensions.items():
        # Add uncertainty for each dimension
        margin += STATE_UNCERTAINTY.get(dim.state, 0)

        # Additional uncertainty for low coverage
        if dim.coverage < LOW_COVERAGE_THRESHOLD:
            margin += CONFIDENCE_MARGIN_LOW_COVERAGE
        elif dim.coverage < HIGH_COVERAGE_THRESHOLD:
            margin += CONFIDENCE_MARGIN_MODERATE_COVERAGE

    # Cap at 30
    return min(margin, MAX_CONFIDENCE_MARGIN)


def _build_breakdown(
    dimensions: dict[str, DimensionScore],
    extra: dict[str, Any],
) -> dict[str, Any]:
    """Build detailed breakdown for reporting."""
    return {
        "dimensions": {
            k: {
                "score": v.score,
                "coverage": v.coverage,
                "state": v.state.value,
                "details": v.details,
            }
            for k, v in dimensions.items()
        },
        "weights": DIMENSION_WEIGHTS,
        "evidence": extra,
    }


__all__ = [
    "DIMENSION_WEIGHTS",
    "DimensionScore",
    "TrustScoreError",
    "TrustScoreResult",
    "calculate_trust_score",
]
