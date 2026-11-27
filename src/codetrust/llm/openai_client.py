"""OpenAI-compatible LLM client for NVIDIA NIM and other OpenAI-compatible APIs.

Implements the LLMClient protocol with structured outputs via json_schema,
Tinyproxy egress routing, bounded retries, and token budgeting.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Sequence
from typing import Any, TypeVar

import httpx
import structlog
from pydantic import BaseModel
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

# OpenAI is an optional dependency - import at runtime
try:
    from openai import AsyncOpenAI
except ImportError:  # pragma: no cover
    AsyncOpenAI = None  # type: ignore[assignment,misc]

from codetrust.config import get_settings
from codetrust.llm.protocol import (
    DataBlock,
    LLMBudgetExceeded,
    LLMCallResult,
    LLMError,
    LLMProviderError,
    LLMValidationError,
)

logger = structlog.get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

# Cost estimates per 1M tokens (USD) - update as needed
MODEL_COSTS = {
    # NVIDIA NIM models (approximate)
    "nemotron-3-ultra": {"input": 0.00, "output": 0.00},  # Free tier
    "nemotron-3-ultra-chat": {"input": 0.00, "output": 0.00},
    "llama-3.1-nemotron-70b": {"input": 0.00, "output": 0.00},
    "nvidia/nemotron-3-ultra": {"input": 0.00, "output": 0.00},
    # Generic fallbacks
    "default": {"input": 5.00, "output": 15.00},
}


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate cost in USD for a completion."""
    costs = MODEL_COSTS.get(model, MODEL_COSTS["default"])
    input_cost = (prompt_tokens / 1_000_000) * costs["input"]
    output_cost = (completion_tokens / 1_000_000) * costs["output"]
    return input_cost + output_cost


MIN_COMPLETION_TOKENS = 100


def _redact_api_key(text: str) -> str:
    """Redact API keys from log output."""
    # Redact common API key patterns
    text = re.sub(r"(sk-[a-zA-Z0-9]{32,})", "[REDACTED]", text)
    text = re.sub(r"(nvapi-[a-zA-Z0-9\-_]{32,})", "[REDACTED]", text)
    text = re.sub(r"(Bearer\s+)[a-zA-Z0-9\-_.]+", r"\1[REDACTED]", text)
    return text


class OpenAICompatibleClient:
    """OpenAI-compatible client for NVIDIA NIM and similar providers.

    Features:
    - Structured outputs via response_format json_schema
    - Tinyproxy egress routing via HTTPS_PROXY env var
    - Bounded retries with exponential backoff on 429/5xx
    - Token budgeting and cost tracking
    - API key redaction in logs
    - Instruction/data separation via DataBlock
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_s: float = 45.0,
        max_retries: int = 3,
    ):
        settings = get_settings()

        self.base_url = base_url or settings.llm_base_url or "https://integrate.api.nvidia.com/v1"
        self.api_key = api_key or (settings.llm_api_key.get_secret_value() if settings.llm_api_key else None)
        self.timeout_s = timeout_s
        self.max_retries = max_retries

        if not self.api_key:
            raise LLMError("LLM_API_KEY not configured")

        if AsyncOpenAI is None:
            raise LLMError("openai package not installed. Install with: pip install codetrust[openai]")

        # Configure HTTP client with proxy support
        proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        if proxy_url:
            logger.info("llm_client_using_proxy", proxy=proxy_url)

        # Create AsyncOpenAI client with custom httpx client for proxy
        http_client = httpx.AsyncClient(
            proxy=proxy_url,
            timeout=httpx.Timeout(timeout_s),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

        self._client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            http_client=http_client,  # type: ignore[arg-type]
        )

        # Track cumulative usage for budget enforcement
        self._total_prompt_tokens = 0
        self._total_completion_tokens = 0
        self._total_cost_usd = 0.0

    def _get_model_name(self, model_tier: str) -> str:
        """Get model name for the given tier."""
        settings = get_settings()
        if model_tier == "triage":
            return settings.llm_model_triage
        elif model_tier == "generate":
            return settings.llm_model_generate
        return settings.llm_model_triage

    def _build_schema(self, schema: type[BaseModel]) -> dict[str, Any]:
        """Convert Pydantic model to JSON schema for OpenAI structured outputs."""
        return schema.model_json_schema()

    def _build_messages(
        self,
        system_prompt: str,
        data_blocks: Sequence[DataBlock],
    ) -> list[dict[str, str]]:
        """Build messages array with instruction/data separation.

        System prompt contains only instructions.
        User message contains all data blocks wrapped in untrusted_data XML.
        """
        # Combine all data blocks into a single user message
        user_content_parts = []
        for block in data_blocks:
            user_content_parts.append(block.to_xml())

        user_content = "\n\n".join(user_content_parts)

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    def _estimate_prompt_tokens(self, messages: list[dict[str, str]]) -> int:
        """Rough token estimation (4 chars ~= 1 token)."""
        total_chars = sum(len(m.get("content", "")) for m in messages)
        return max(1, total_chars // 4)

    async def complete_structured(
        self,
        *,
        schema: type[T],
        system_prompt: str,
        data_blocks: Sequence[DataBlock],
        model_tier: str,
        budget_tokens: int,
        temperature: float = 0.0,
    ) -> LLMCallResult[T]:
        """Execute a structured completion call with retries and budgeting."""
        model = self._get_model_name(model_tier)
        json_schema = self._build_schema(schema)
        messages = self._build_messages(system_prompt, data_blocks)

        # Estimate prompt tokens and check budget
        estimated_prompt_tokens = self._estimate_prompt_tokens(messages)
        max_completion_tokens = budget_tokens - estimated_prompt_tokens - 500  # buffer

        if max_completion_tokens <= MIN_COMPLETION_TOKENS:
            raise LLMBudgetExceeded(
                f"Insufficient budget: {budget_tokens} tokens, prompt uses ~{estimated_prompt_tokens}"
            )

        # Build the request
        request_params = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_completion_tokens": max_completion_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": json_schema,
                },
            },
        }

        # Retry logic with exponential backoff
        retryer = AsyncRetrying(
            retry=retry_if_exception_type((LLMProviderError, httpx.HTTPStatusError)),
            wait=wait_exponential_jitter(initial=1.0, max=10.0),
            stop=stop_after_attempt(self.max_retries),
            reraise=True,
        )

        start_time = time.perf_counter()

        try:
            async for attempt in retryer:
                with attempt:
                    logger.debug(
                        "llm_request",
                        model=model,
                        model_tier=model_tier,
                        prompt_tokens_est=estimated_prompt_tokens,
                        budget_tokens=budget_tokens,
                        attempt=attempt.retry_state.attempt_number,
                    )

                    response = await self._client.chat.completions.create(**request_params)  # type: ignore[call-overload]

        except Exception as e:
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            logger.error(
                "llm_request_failed",
                model=model,
                model_tier=model_tier,
                error=_redact_api_key(str(e)),
                latency_ms=latency_ms,
            )
            if isinstance(e, LLMError):
                raise
            if isinstance(e, httpx.HTTPStatusError):
                raise LLMProviderError(
                    f"Provider error: {e.response.status_code}",
                    status_code=e.response.status_code,
                    retry_after=float(e.response.headers.get("Retry-After", 0)) or None,
                ) from e
            raise LLMError(f"LLM call failed: {_redact_api_key(str(e))}") from e

        latency_ms = int((time.perf_counter() - start_time) * 1000)

        # Extract response
        if not response.choices or not response.choices[0].message.content:
            raise LLMValidationError("Empty response from LLM")

        raw_content = response.choices[0].message.content
        usage = response.usage

        prompt_tokens = usage.prompt_tokens if usage else estimated_prompt_tokens
        completion_tokens = usage.completion_tokens if usage else 0

        # Update cumulative tracking
        self._total_prompt_tokens += prompt_tokens
        self._total_completion_tokens += completion_tokens
        cost = _estimate_cost(model, prompt_tokens, completion_tokens)
        self._total_cost_usd += cost

        # Parse and validate JSON
        try:
            parsed_data = json.loads(raw_content)
            parsed = schema.model_validate(parsed_data)
        except json.JSONDecodeError as e:
            raise LLMValidationError(f"Invalid JSON in response: {e}") from e
        except Exception as e:
            raise LLMValidationError(f"Schema validation failed: {e}") from e

        logger.info(
            "llm_request_complete",
            model=model,
            model_tier=model_tier,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            latency_ms=latency_ms,
        )

        return LLMCallResult(
            parsed=parsed,
            raw_response=raw_content,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost,
            latency_ms=latency_ms,
        )

    def get_usage_stats(self) -> dict[str, Any]:
        """Get cumulative usage statistics."""
        return {
            "total_prompt_tokens": self._total_prompt_tokens,
            "total_completion_tokens": self._total_completion_tokens,
            "total_cost_usd": self._total_cost_usd,
        }

    def reset_usage_stats(self) -> None:
        """Reset cumulative usage statistics."""
        self._total_prompt_tokens = 0
        self._total_completion_tokens = 0
        self._total_cost_usd = 0.0

    async def close(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.close()
