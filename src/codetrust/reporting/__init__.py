"""PR Report Formatter for CodeTrust.

Converts Trust Score, confidence interval, dimension breakdown,
and verified findings into the final GitHub Check Run summary markdown
and inline PR annotations (respecting GitHub's 50-annotation batch limit).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from codetrust.db.models.base import CheckConclusion, DimensionState
from codetrust.github.client import CheckRunOutput
from codetrust.scoring import TrustScoreResult

# GitHub API limits
MAX_ANNOTATIONS_PER_REQUEST = 50
MAX_ANNOTATIONS_TOTAL = 1000  # GitHub's total limit per check run


@dataclass(frozen=True, slots=True)
class FindingAnnotation:
    """Annotation for a single finding to display in PR."""

    path: str
    start_line: int
    end_line: int
    annotation_level: str  # "failure", "warning", "notice"
    message: str
    title: str | None = None
    raw_details: str | None = None


def build_check_run_output(
    *,
    trust_score_result: TrustScoreResult,
    engine_version: str,
    rubric_version: str,
    scoring_version: str,
    gate_threshold: int | None = None,
    gate_mode: str = "LOWER_BOUND",
    annotations: list[FindingAnnotation] | None = None,
) -> CheckRunOutput:
    """Build the GitHub Check Run output from trust score result.

    Args:
        trust_score_result: Calculated trust score with dimensions
        engine_version: Engine version string
        rubric_version: Rubric version string
        scoring_version: Scoring version string
        gate_threshold: Gate threshold for pass/fail
        gate_mode: "POINT" or "LOWER_BOUND"
        annotations: Optional list of finding annotations (max 50 per batch)

    Returns:
        CheckRunOutput ready for GitHub API
    """
    score = trust_score_result.trust_score
    lower = trust_score_result.score_lower

    # Determine conclusion based on gate
    conclusion = CheckConclusion.SUCCESS
    if gate_threshold is not None:
        passed = lower >= gate_threshold if gate_mode == "LOWER_BOUND" else score >= gate_threshold
        conclusion = CheckConclusion.SUCCESS if passed else CheckConclusion.FAILURE

    # Build summary markdown
    summary_lines = _build_summary(trust_score_result, gate_threshold, gate_mode, conclusion)

    # Title
    title = f"CodeTrust Analysis Complete - Trust Score: {score}"

    # Build annotations (limit to 50 per batch)
    limited_annotations = annotations[:MAX_ANNOTATIONS_PER_REQUEST] if annotations else []

    return CheckRunOutput(
        title=title,
        summary="\n".join(summary_lines),
        text=(f"Engine v{engine_version} | Rubric v{rubric_version} | Scoring v{scoring_version}"),
        annotations=limited_annotations,
    )


def _build_summary(
    result: TrustScoreResult,
    gate_threshold: int | None,
    gate_mode: str,
    conclusion: CheckConclusion,
) -> list[str]:
    """Build the summary markdown lines."""
    lines = []

    # Trust Score with confidence interval
    score = result.trust_score
    margin = result.confidence_margin
    lower = result.score_lower
    upper = result.score_upper

    # Confidence indicator thresholds
    HIGH_CONFIDENCE_MARGIN = 5
    MEDIUM_CONFIDENCE_MARGIN = 15

    margin = result.confidence_margin
    if margin <= HIGH_CONFIDENCE_MARGIN:
        confidence_emoji = "🟢"
        confidence_label = "High Confidence"
    elif margin <= MEDIUM_CONFIDENCE_MARGIN:
        confidence_emoji = "🟡"
        confidence_label = "Medium Confidence"
    else:
        confidence_emoji = "🔴"
        confidence_label = "Low Confidence"

    lines.append(f"**Trust Score: {score}/100** {confidence_emoji} ({confidence_label})")
    lines.append(f"**Confidence Interval: [{lower}, {upper}]** (±{margin})")
    lines.append("")

    # Gate status
    if gate_threshold is not None:
        if gate_mode == "LOWER_BOUND":
            gate_status = "✅ PASS" if lower >= gate_threshold else "❌ FAIL"
            lines.append(f"**Gate (lower bound ≥ {gate_threshold}):** {gate_status}")
        else:
            gate_status = "✅ PASS" if score >= gate_threshold else "❌ FAIL"
            lines.append(f"**Gate (point ≥ {gate_threshold}):** {gate_status}")
        lines.append("")

    # Dimension breakdown
    lines.append("**Dimension Breakdown:**")
    lines.append("")

    # Order: E, M, S, C, D
    dim_order = ["E", "M", "S", "C", "D"]
    dim_names = {
        "E": "Exploitability",
        "M": "Mutability",
        "S": "Security",
        "C": "Correctness",
        "D": "Dependencies",
    }

    for dim_key in dim_order:
        dim = result.dimensions.get(dim_key)
        if not dim:
            continue

        state_emoji = _get_state_emoji(dim.state)
        weight = result.breakdown.get("weights", {}).get(dim_key, 0)
        lines.append(
            f"- **{dim_names[dim_key]} ({dim_key})**: {dim.score:.1f}/100 "
            f"(weight: {weight}%, coverage: {dim.coverage:.0%}, {state_emoji} {dim.state.value})"
        )

        # Add key details
        factors = dim.details.get("factors", [])
        for factor in factors[:3]:  # Limit to top 3 factors
            lines.append(f"  - {factor}")

    lines.append("")

    # Finding counts
    lines.append("**Finding Summary:**")
    lines.append(f"- **Verified**: {result.verified_count}")
    lines.append(f"- **High/Critical**: {result.high_count}")
    lines.append(f"- **Medium**: {result.medium_count}")
    lines.append(f"- **Low**: {result.low_count}")

    return lines


def _get_state_emoji(state: DimensionState) -> str:
    """Get emoji for dimension state."""
    if state == DimensionState.EVALUATED:
        return "✅"
    elif state == DimensionState.NOT_APPLICABLE:
        return "⏭️"
    else:  # UNAVAILABLE
        return "⚠️"


def build_finding_annotations(
    findings: list[dict[str, Any]],
    max_annotations: int = MAX_ANNOTATIONS_PER_REQUEST,
) -> list[FindingAnnotation]:
    """Convert findings to GitHub check run annotations.

    Args:
        findings: List of finding dicts with path, line_start, line_end, severity, message, etc.
        max_annotations: Maximum annotations to return (default 50)

    Returns:
        List of FindingAnnotation objects
    """
    annotations = []

    # Sort by severity (high first) then by file
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    sorted_findings = sorted(
        findings,
        key=lambda f: (
            severity_order.get(f.get("severity", "INFO").upper(), 5),
            f.get("file_path", ""),
            f.get("line_start", 0),
        ),
    )

    for finding in sorted_findings[:max_annotations]:
        path = finding.get("file_path", "")
        if not path:
            continue

        start_line = finding.get("line_start", 1)
        end_line = finding.get("line_end", start_line)
        severity = finding.get("severity", "INFO").upper()
        message = finding.get("message", "Security finding")
        rule_id = finding.get("rule_id", "")
        cwe_ids = finding.get("cwe_ids", [])

        # Map severity to annotation level
        if severity in ("CRITICAL", "HIGH"):
            annotation_level = "failure"
        elif severity == "MEDIUM":
            annotation_level = "warning"
        else:
            annotation_level = "notice"

        # Build title
        title_parts = []
        if rule_id:
            title_parts.append(rule_id)
        if cwe_ids:
            title_parts.append(f"CWE-{cwe_ids[0]}")
        title = " | ".join(title_parts) if title_parts else "Security Finding"

        # Build message
        msg_parts = [f"**{severity}**: {message}"]
        if rule_id:
            msg_parts.append(f"Rule: `{rule_id}`")
        if cwe_ids:
            msg_parts.append(f"CWE: {', '.join(f'CWE-{c}' for c in cwe_ids)}")

        # Add LLM triage info if available
        llm_verdict = finding.get("llm_verdict")
        if llm_verdict:
            msg_parts.append(f"LLM Triage: **{llm_verdict}**")
            confidence = finding.get("confidence")
            if confidence is not None:
                msg_parts.append(f"Confidence: {confidence:.0%}")

        # Add probe verification info
        if finding.get("verified"):
            msg_parts.append("✅ **Exploit probe reproduced**")

        full_message = "<br>".join(msg_parts)

        annotations.append(
            FindingAnnotation(
                path=path,
                start_line=start_line,
                end_line=end_line,
                annotation_level=annotation_level,
                message=full_message,
                title=title,
                raw_details=finding.get("snippet", ""),
            )
        )

    return annotations


def split_annotations_into_batches(
    annotations: list[FindingAnnotation],
    batch_size: int = MAX_ANNOTATIONS_PER_REQUEST,
) -> list[list[FindingAnnotation]]:
    """Split annotations into batches respecting GitHub API limits."""
    batches = []
    for i in range(0, len(annotations), batch_size):
        batches.append(annotations[i : i + batch_size])
    return batches


__all__ = [
    "MAX_ANNOTATIONS_PER_REQUEST",
    "FindingAnnotation",
    "build_check_run_output",
    "build_finding_annotations",
    "split_annotations_into_batches",
]
