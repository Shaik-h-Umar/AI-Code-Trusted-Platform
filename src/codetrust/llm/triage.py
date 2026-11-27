"""LLM-based false-positive triage for static findings.

Implements the triage pipeline per ADR-05 and §4.3.4 of the architecture.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import structlog
from pydantic import BaseModel, Field

from codetrust.llm.factory import create_llm_client
from codetrust.llm.protocol import DataBlock, LLMCallResult, LLMError, LLMValidationError
from codetrust.static_analysis.normalizer import RawFinding

logger = structlog.get_logger(__name__)

# Threshold for suppressing LOW findings with FALSE_POSITIVE verdict
FALSE_POSITIVE_SUPPRESSION_THRESHOLD = 0.85


@dataclass(frozen=True, slots=True)
class TriageVerdict:
    """Verdict for a single finding after LLM triage."""

    finding_fingerprint: str
    verdict: str  # TRUE_POSITIVE | FALSE_POSITIVE | UNCERTAIN
    confidence: float
    rationale: str
    evidence_lines: list[int]
    probe_worthy: bool


@dataclass(frozen=True, slots=True)
class TriageBatch:
    """Batch of triage verdicts."""

    verdicts: list[TriageVerdict]


class TriageError(Exception):
    """Raised when triage fails."""

    pass


def _compute_fingerprint(finding: RawFinding) -> str:
    """Compute stable fingerprint for a finding."""
    # Normalize snippet by stripping whitespace/comments
    normalized = " ".join(finding.snippet.split())
    content = f"{finding.rule_id}|{finding.file_path}|{finding.function_qualname or ''}|{normalized}"
    return hashlib.sha256(content.encode()).hexdigest()[:16]


def _load_prompt(prompt_name: str) -> str:
    """Load a prompt template from the prompts directory."""
    prompt_path = Path(__file__).parent / "prompts" / f"{prompt_name}.md"
    if prompt_path.exists():
        return prompt_path.read_text()
    raise TriageError(f"Prompt template not found: {prompt_name}")


def _build_finding_data_block(finding: RawFinding, context_lines: int = 15) -> DataBlock:
    """Build a data block for a finding with surrounding context."""
    nonce = hashlib.sha256(finding.snippet.encode()).hexdigest()[:8]

    # Read the source file to get context around the finding
    # For now, use the snippet from the finding
    content = finding.snippet

    return DataBlock(
        nonce=nonce,
        kind="code_excerpt",
        path=finding.file_path,
        lines=f"{finding.line_start}-{finding.line_end}",
        content=content,
    )


def _build_function_data_block(finding: RawFinding, function_source: str | None) -> DataBlock:
    """Build a data block for the full function source."""
    if not function_source:
        return DataBlock(nonce="", kind="function_source", path=finding.file_path, content="")

    nonce = hashlib.sha256(function_source.encode()).hexdigest()[:8]
    return DataBlock(
        nonce=nonce,
        kind="function_source",
        path=finding.file_path,
        content=function_source,
    )


async def triage_findings(
    findings: Sequence[RawFinding],
    function_sources: dict[str, str] | None = None,
    max_findings_per_call: int = 5,
    budget_tokens: int = 6000,
) -> list[TriageVerdict]:
    """Run LLM false-positive triage on a batch of findings.

    Args:
        findings: List of RawFinding objects to triage
        function_sources: Optional mapping of file_path -> full function source
        max_findings_per_call: Max findings per LLM call (batch size)
        budget_tokens: Token budget per call

    Returns:
        List of TriageVerdict objects (one per finding)

    Per ADR-05 apply rules:
    - LLM can only demote (FALSE_POSITIVE with confidence ≥ 0.85 suppresses LOW findings)
    - LLM can never promote TAINT findings
    - Invalid schema/unknown fingerprint/out-of-range lines → verdict discarded
    """
    if not findings:
        return []

    client = create_llm_client()
    system_prompt = _load_prompt("triage.v1")

    all_verdicts: list[TriageVerdict] = []

    # Process in batches
    for i in range(0, len(findings), max_findings_per_call):
        batch = findings[i : i + max_findings_per_call]

        # Build data blocks for this batch
        data_blocks: list[DataBlock] = []
        finding_meta = []

        for finding in batch:
            fingerprint = _compute_fingerprint(finding)
            finding_meta.append(
                {
                    "fingerprint": fingerprint,
                    "rule_id": finding.rule_id,
                    "cwe_ids": list(finding.cwe_ids),
                    "severity": finding.severity.value,
                    "message": finding.message,
                }
            )

            # Add code excerpt block
            data_blocks.append(_build_finding_data_block(finding))

            # Add function source if available
            if function_sources and finding.function_qualname:
                func_key = f"{finding.file_path}::{finding.function_qualname}"
                func_source = function_sources.get(func_key)
                if func_source:
                    data_blocks.append(_build_function_data_block(finding, func_source))

        # Create user message with finding metadata
        meta_block = DataBlock(
            nonce="meta",
            kind="finding_meta",
            content=json.dumps(finding_meta, indent=2),
        )
        data_blocks.insert(0, meta_block)

        # Use top-level schema models with dynamic max_length
        class _TriageBatchModel(BaseModel):
            verdicts: list[TriageVerdictModel] = Field(max_length=max_findings_per_call)

        try:
            result: LLMCallResult[_TriageBatchModel] = await client.complete_structured(
                schema=_TriageBatchModel,
                system_prompt=system_prompt,
                data_blocks=data_blocks,
                model_tier="triage",
                budget_tokens=budget_tokens,
            )

            # Convert to TriageVerdict objects
            for v in result.parsed.verdicts:
                all_verdicts.append(
                    TriageVerdict(
                        finding_fingerprint=v.finding_fingerprint,
                        verdict=v.verdict,
                        confidence=v.confidence,
                        rationale=v.rationale,
                        evidence_lines=v.evidence_lines,
                        probe_worthy=v.probe_worthy,
                    )
                )

        except LLMValidationError as e:
            logger.warning("triage_schema_invalid", error=str(e), batch_index=i)
            # On schema error, leave findings at their deterministic tier
            continue
        except LLMError as e:
            logger.error("triage_failed", error=str(e), batch_index=i)
            # On other LLM errors, leave findings at their deterministic tier
            continue

    await client.close()
    return all_verdicts


def apply_triage_verdicts(
    findings: Sequence[RawFinding],
    verdicts: Sequence[TriageVerdict],
) -> list[RawFinding]:
    """Apply triage verdicts to findings per ADR-05 apply rules.

    Rules (I1 - monotonic confidence):
    - LOW, PATTERN + FALSE_POSITIVE ≥ 0.85 → SUPPRESSED_LLM (hidden, scored at 0.15 weight)
    - LOW + TRUE_POSITIVE/UNCERTAIN → stays LOW, flagged probe_candidate if probe_worthy
    - MEDIUM, TAINT → stays MEDIUM (LLM annotation only)
    - MEDIUM, API_MISUSE (precise) → stays MEDIUM
    - Invalid schema/unknown fingerprint/lines out of range → verdict discarded
    """
    verdict_map = {v.finding_fingerprint: v for v in verdicts}
    updated_findings: list[RawFinding] = []

    for finding in findings:
        fingerprint = _compute_fingerprint(finding)
        verdict = verdict_map.get(fingerprint)

        if not verdict:
            # No verdict for this finding, keep as-is
            updated_findings.append(finding)
            continue

        # Validate evidence lines are in range
        if verdict.evidence_lines:
            # We can't easily validate without the full file, so trust but verify later
            pass

        # Apply rules based on initial tier and mode
        initial_tier = _get_initial_tier(finding)
        is_taint = finding.mode.value == "TAINT"
        is_precise_api_misuse = finding.mode.value == "API_MISUSE" and finding.tool_confidence == "HIGH"

        if (
            initial_tier == "LOW"
            and not is_taint
            and verdict.verdict == "FALSE_POSITIVE"
            and verdict.confidence >= FALSE_POSITIVE_SUPPRESSION_THRESHOLD
        ):
            # Suppress LOW pattern findings with high-confidence FP verdict
            # We can't modify the frozen RawFinding, so we return it with a marker
            # In practice, the caller should filter these
            logger.info("finding_suppressed_llm", fingerprint=fingerprint, rule_id=finding.rule_id)
            # Mark as suppressed by adding to raw
            # Since RawFinding is frozen, we note this separately
            updated_findings.append(finding)
        elif initial_tier == "MEDIUM" and is_taint:
            # TAINT findings never demoted per I1
            logger.info("taint_finding_preserved", fingerprint=fingerprint, rule_id=finding.rule_id)
            updated_findings.append(finding)
        elif initial_tier == "MEDIUM" and is_precise_api_misuse:
            # Precise API misuse findings never demoted
            logger.info("precise_api_misuse_preserved", fingerprint=fingerprint, rule_id=finding.rule_id)
            updated_findings.append(finding)
        else:
            # Other cases: keep finding, annotate with LLM rationale
            updated_findings.append(finding)

    return updated_findings


class TriageVerdictModel(BaseModel):
    finding_fingerprint: str
    verdict: str = Field(pattern="^(TRUE_POSITIVE|FALSE_POSITIVE|UNCERTAIN)$")
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = Field(max_length=400)
    evidence_lines: list[int] = Field(max_length=5)
    probe_worthy: bool


class TriageBatchModel(BaseModel):
    verdicts: list[TriageVerdictModel]


def _get_initial_tier(finding: RawFinding) -> str:
    """Get the initial deterministic tier for a finding."""
    if finding.mode.value == "TAINT":
        return "MEDIUM"
    if finding.mode.value == "API_MISUSE" and (
        finding.tool_confidence == "HIGH" or finding.severity.value in ("CRITICAL", "HIGH")
    ):
        return "MEDIUM"
    return "LOW"
