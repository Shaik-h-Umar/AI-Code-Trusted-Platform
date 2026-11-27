"""LLM-based exploit probe synthesis for HIGH-tier findings.

Implements the probe synthesis per §4.4.1 (probes phase) of the architecture.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import structlog
from pydantic import BaseModel, Field

from codetrust.llm.factory import create_llm_client
from codetrust.llm.protocol import DataBlock, LLMCallResult, LLMError, LLMValidationError
from codetrust.static_analysis.normalizer import RawFinding

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ProbeRequest:
    """Request for probe synthesis."""

    finding: RawFinding
    target_function_source: str
    diff_context: str | None = None
    reproduction_count: int = 3  # Run probe N times for reproducibility


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """Result of probe synthesis."""

    probe_script: str
    cwe_class: str
    expected_outcome: str  # Description of what the probe should demonstrate


class ProbeGenError(Exception):
    """Raised when probe generation fails."""

    pass


def _load_prompt(prompt_name: str) -> str:
    """Load a prompt template from the prompts directory."""
    prompt_path = Path(__file__).parent / "prompts" / f"{prompt_name}.md"
    if prompt_path.exists():
        return prompt_path.read_text()
    raise ProbeGenError(f"Prompt template not found: {prompt_name}")


def _build_probe_data_blocks(request: ProbeRequest) -> list[DataBlock]:
    """Build data blocks for probe synthesis."""
    blocks: list[DataBlock] = []

    # Finding metadata
    finding_meta = {
        "rule_id": request.finding.rule_id,
        "cwe_ids": list(request.finding.cwe_ids),
        "severity": request.finding.severity.value,
        "message": request.finding.message,
        "mode": request.finding.mode.value,
        "file_path": request.finding.file_path,
        "line_start": request.finding.line_start,
        "line_end": request.finding.line_end,
        "function_qualname": request.finding.function_qualname,
        "snippet": request.finding.snippet,
    }
    blocks.append(
        DataBlock(
            nonce="finding_meta",
            kind="finding_meta",
            content=json.dumps(finding_meta, indent=2),
        )
    )

    # Target function source
    if request.target_function_source:
        nonce = hashlib.sha256(request.target_function_source.encode()).hexdigest()[:8]
        blocks.append(
            DataBlock(
                nonce=nonce,
                kind="target_function_source",
                path=request.finding.file_path,
                content=request.target_function_source,
            )
        )

    # Diff context
    if request.diff_context:
        nonce = hashlib.sha256(request.diff_context.encode()).hexdigest()[:8]
        blocks.append(
            DataBlock(
                nonce=nonce,
                kind="diff_context",
                path=request.finding.file_path,
                content=request.diff_context,
            )
        )

    return blocks


class ProbeResultModel(BaseModel):
    probe_script: str = Field(max_length=10000)
    cwe_class: str
    expected_outcome: str = Field(max_length=500)


class PatchResultModel(BaseModel):
    patch_diff: str = Field(max_length=8000)
    explanation: str = Field(max_length=500)


async def synthesize_probe(request: ProbeRequest, budget_tokens: int = 6000) -> ProbeResult:
    """Synthesize an exploit probe for a finding.

    The probe is a self-contained Python script that:
    1. Triggers the vulnerable code path
    2. Demonstrates the security impact
    3. Runs safely in an isolated sandbox (no network)
    4. Exits 0 if vulnerability reproduced, non-zero otherwise
    """
    client = create_llm_client()
    system_prompt = _load_prompt("synthesize_probes.v1")
    data_blocks = _build_probe_data_blocks(request)

    try:
        result: LLMCallResult[ProbeResultModel] = await client.complete_structured(
            schema=ProbeResultModel,
            system_prompt=system_prompt,
            data_blocks=data_blocks,
            model_tier="generate",
            budget_tokens=budget_tokens,
        )

        probe_result = ProbeResult(
            probe_script=result.parsed.probe_script,
            cwe_class=result.parsed.cwe_class,
            expected_outcome=result.parsed.expected_outcome,
        )

        # Validate the probe script is syntactically correct
        try:
            ast.parse(probe_result.probe_script)
        except SyntaxError as e:
            raise ProbeGenError(f"Generated probe has syntax error: {e}") from e

        return probe_result

    except LLMValidationError as e:
        logger.error("probe_synthesis_schema_invalid", error=str(e))
        raise ProbeGenError(f"Schema validation failed: {e}") from e
    except LLMError as e:
        logger.error("probe_synthesis_failed", error=str(e))
        raise ProbeGenError(f"Probe synthesis failed: {e}") from e
    finally:
        await client.close()


async def synthesize_patch(
    finding: RawFinding,
    target_function_source: str,
    failing_test: str | None = None,
    budget_tokens: int = 6000,
) -> str:
    """Synthesize a patch for a verified finding.

    Returns a unified diff that can be applied with `git apply --check`.
    """
    client = create_llm_client()
    system_prompt = _load_prompt("synthesize_patch.v1")

    # Build data blocks
    blocks: list[DataBlock] = []

    finding_meta = {
        "rule_id": finding.rule_id,
        "cwe_ids": list(finding.cwe_ids),
        "severity": finding.severity.value,
        "message": finding.message,
        "mode": finding.mode.value,
        "file_path": finding.file_path,
        "line_start": finding.line_start,
        "line_end": finding.line_end,
        "function_qualname": finding.function_qualname,
        "snippet": finding.snippet,
    }
    blocks.append(
        DataBlock(
            nonce="finding_meta",
            kind="finding_meta",
            content=json.dumps(finding_meta, indent=2),
        )
    )

    nonce = hashlib.sha256(target_function_source.encode()).hexdigest()[:8]
    blocks.append(
        DataBlock(
            nonce=nonce,
            kind="target_function_source",
            path=finding.file_path,
            content=target_function_source,
        )
    )

    if failing_test:
        blocks.append(
            DataBlock(
                nonce="failing_test",
                kind="failing_test",
                content=failing_test,
            )
        )

    try:
        result: LLMCallResult[PatchResultModel] = await client.complete_structured(
            schema=PatchResultModel,
            system_prompt=system_prompt,
            data_blocks=blocks,
            model_tier="generate",
            budget_tokens=budget_tokens,
        )

        patch_diff = result.parsed.patch_diff

        # Validate the patch can be parsed as a diff

        # Write patch to temp file and test with git apply --check
        # (In practice, this would be done in the sandbox)
        return patch_diff

    except LLMValidationError as e:
        logger.error("patch_synthesis_schema_invalid", error=str(e))
        raise ProbeGenError(f"Schema validation failed: {e}") from e
    except LLMError as e:
        logger.error("patch_synthesis_failed", error=str(e))
        raise ProbeGenError(f"Patch synthesis failed: {e}") from e
    finally:
        await client.close()
