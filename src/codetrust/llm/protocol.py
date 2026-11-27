"""LLM Client Protocol for CodeTrust.

Provider-agnostic interface for structured LLM calls with strict output validation.
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)
R = TypeVar("R", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class DataBlock:
    """Untrusted data block with instruction/data separation.

    Per ADR-05: All repo-derived content is wrapped in these blocks
    with a unique nonce to prevent prompt injection.
    """

    nonce: str
    kind: str  # e.g., "code_excerpt", "function_source", "diff_hunk"
    path: str | None = None
    lines: str | None = None
    content: str = ""

    def to_xml(self) -> str:
        """Render as XML with nonce for injection defense."""
        attrs = [f'id="{self.nonce}"', f'kind="{self.kind}"']
        if self.path:
            attrs.append(f'path="{self.path}"')
        if self.lines:
            attrs.append(f'lines="{self.lines}"')
        return f"<untrusted_data {' '.join(attrs)}>{self.content}</untrusted_data>"


@dataclass(frozen=True, slots=True)
class LLMCallResult[T: BaseModel]:
    """Result of an LLM call with metadata."""

    parsed: T
    raw_response: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: int


class LLMClient(Protocol):
    """Provider-agnostic LLM client protocol.

    Implementations must enforce:
    - Structured output via JSON schema (no free-text parsing)
    - Instruction/data separation via DataBlock
    - Monotonic confidence (I1): LLM can only demote, never promote
    - Bounded retries with exponential backoff
    - Token/cost budgets
    """

    @abstractmethod
    async def complete_structured(
        self,
        *,
        schema: type[T],
        system_prompt: str,
        data_blocks: Sequence[DataBlock],
        model_tier: str,  # "triage" or "generate"
        budget_tokens: int,
        temperature: float = 0.0,
    ) -> LLMCallResult[T]:
        """Execute a structured completion call.

        Args:
            schema: Pydantic model for output validation
            system_prompt: Static instructions (never contains repo data)
            data_blocks: Repo-derived content wrapped in untrusted_data blocks
            model_tier: "triage" (cheap/fast) or "generate" (stronger)
            budget_tokens: Max tokens for this call (prompt + completion)
            temperature: Sampling temperature (default 0.0 for determinism)

        Returns:
            LLMCallResult with parsed and validated output

        Raises:
            LLMError: On validation failure, budget exceeded, or provider error
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """Close any underlying HTTP clients."""
        ...


class LLMError(Exception):
    """Base exception for LLM errors."""

    pass


class LLMValidationError(LLMError):
    """Raised when LLM output fails schema validation."""

    pass


class LLMBudgetExceeded(LLMError):
    """Raised when token/cost budget is exceeded."""

    pass


class LLMProviderError(LLMError):
    """Raised when provider returns an error (rate limit, server error)."""

    def __init__(self, message: str, status_code: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after
