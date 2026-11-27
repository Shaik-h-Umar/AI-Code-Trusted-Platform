"""LLM Pipeline Orchestration for CodeTrust.

This module provides:
- Provider-agnostic LLM client protocol (LLMClient)
- Implementations for Anthropic and OpenAI-compatible (NVIDIA NIM) providers
- Structured output validation via Pydantic
- Prompt templates for triage, test generation, probe synthesis, and patch synthesis
- Token budgeting, retries, and cost tracking
"""

from codetrust.llm.factory import create_llm_client
from codetrust.llm.probes import ProbeRequest, ProbeResult, synthesize_patch, synthesize_probe
from codetrust.llm.protocol import (
    DataBlock,
    LLMBudgetExceeded,
    LLMCallResult,
    LLMClient,
    LLMError,
    LLMProviderError,
    LLMValidationError,
)
from codetrust.llm.testgen import (
    ContextBundle,
    GeneratedTest,
    GeneratedTestSet,
    TargetFunction,
    generate_tests_for_target,
)
from codetrust.llm.triage import TriageVerdict, apply_triage_verdicts, triage_findings

__all__ = [
    "ContextBundle",
    "DataBlock",
    "GeneratedTest",
    "GeneratedTestSet",
    "LLMBudgetExceeded",
    "LLMCallResult",
    "LLMClient",
    "LLMError",
    "LLMProviderError",
    "LLMValidationError",
    "ProbeRequest",
    "ProbeResult",
    "TargetFunction",
    "TriageVerdict",
    "apply_triage_verdicts",
    "create_llm_client",
    "generate_tests_for_target",
    "synthesize_patch",
    "synthesize_probe",
    "triage_findings",
]
