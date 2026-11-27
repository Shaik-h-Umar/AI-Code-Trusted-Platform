"""Anthropic LLM client for CodeTrust.

Implements the LLMClient protocol using forced tool-use for structured outputs,
with Tinyproxy egress routing, bounded retries, and token budgeting.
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
from anthropic import AsyncAnthropic
from pydantic import BaseModel
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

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

# Cost estimates per 1M tokens (USD)
ANTHROPIC_MODEL_COSTS = {
    "claude-haiku-5-5": {"input": 0.25, "output": 1.25},
    "claude-sonnet-5-5": {"input": 3.00, "output": 15.00},
    "claude-opus-5-5": {"input": 15.00, "output": 75.00},
    "default": {"input": 3.00, "output": 15.00},
}


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate cost in USD for a completion."""
    costs = ANTHROPIC_MODEL_COSTS.get(model, ANTHROPIC_MODEL_COSTS["default"])
    input_cost = (prompt_tokens / 1_000_000) * costs["input"]
    output_cost = (completion_tokens / 1_000_000) * costs["output"]
    return input_cost + output_cost


MIN_COMPLETION_TOKENS = 100


def _redact_api_key(text: str) -> str:
    """Redact API keys from log output."""
    text = re.sub(r"(sk-ant-[a-zA-Z0-9\-_]{32,})", "[REDACTED]", text)
    text = re.sub(r"(Bearer\s+)[a-zA-Z0-9\-_.]+", r"\1[REDACTED]", text)
    return text


class AnthropicClient:
    """Anthropic client using forced tool-use for structured outputs.

    Features:
    - Structured outputs via tool-use with JSON schema
    - Tinyproxy egress routing via HTTPS_PROXY env var
    - Bounded retries with exponential backoff on 429/5xx
    - Token budgeting and cost tracking
    - API key redaction in logs
    - Instruction/data separation via DataBlock
    """

    def __init__(
        self,
        api_key: str | None = None,
        timeout_s: float = 45.0,
        max_retries: int = 3,
    ):
        settings = get_settings()

        self.api_key = api_key or (settings.llm_api_key.get_secret_value() if settings.llm_api_key else None)
        self.timeout_s = timeout_s
        self.max_retries = max_retries

        if not self.api_key:
            raise LLMError("LLM_API_KEY not configured")

        # Configure HTTP client with proxy support
        proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        if proxy_url:
            logger.info("llm_client_using_proxy", proxy=proxy_url)

        http_client = httpx.AsyncClient(
            proxy=proxy_url,
            timeout=httpx.Timeout(timeout_s),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

        self._client = AsyncAnthropic(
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

    def _build_tool_schema(self, schema: type[BaseModel]) -> dict[str, Any]:
        """Convert Pydantic model to Anthropic tool schema."""
        json_schema = schema.model_json_schema()
        return {
            "name": schema.__name__,
            "description": f"Structured output for {schema.__name__}",
            "input_schema": json_schema,
        }

    def _build_messages(
        self,
        system_prompt: str,
        data_blocks: Sequence[DataBlock],
    ) -> list[dict[str, str]]:
        """Build messages array with instruction/data separation.

        System prompt contains only instructions.
        User message contains all data blocks wrapped in untrusted_data XML.
        """
        user_content_parts = []
        for block in data_blocks:
            user_content_parts.append(block.to_xml())

        user_content = "\n\n".join(user_content_parts)

        return [
            {"role": "user", "content": user_content},
        ]

    def _estimate_prompt_tokens(self, system_prompt: str, messages: list[dict[str, str]]) -> int:
        """Rough token estimation (4 chars ~= 1 token)."""
        total_chars = len(system_prompt) + sum(len(m.get("content", "")) for m in messages)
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
        tool_schema = self._build_tool_schema(schema)
        messages = self._build_messages(system_prompt, data_blocks)

        # Estimate prompt tokens and check budget
        estimated_prompt_tokens = self._estimate_prompt_tokens(system_prompt, messages)
        max_completion_tokens = budget_tokens - estimated_prompt_tokens - 500  # buffer

        if max_completion_tokens <= MIN_COMPLETION_TOKENS:
            raise LLMBudgetExceeded(
                f"Insufficient budget: {budget_tokens} tokens, prompt uses ~{estimated_prompt_tokens}"
            )

        # Build the request with forced tool use
        request_params = {
            "model": model,
            "system": system_prompt,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_completion_tokens,
            "tools": [tool_schema],
            "tool_choice": {"type": "tool", "name": schema.__name__},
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

                    response = await self._client.messages.create(**request_params)  # type: ignore[call-overload]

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

        # Extract tool use result
        if not response.content:
            raise LLMValidationError("Empty response from LLM")

        tool_use = None
        for block in response.content:
            if block.type == "tool_use" and block.name == schema.__name__:
                tool_use = block
                break

        if not tool_use:
            raise LLMValidationError(f"No tool use found in response for {schema.__name__}")

        raw_content = json.dumps(tool_use.input)
        usage = response.usage

        prompt_tokens = usage.input_tokens if usage else estimated_prompt_tokens
        completion_tokens = usage.output_tokens if usage else 0

        # Update cumulative tracking
        self._total_prompt_tokens += prompt_tokens
        self._total_completion_tokens += completion_tokens
        cost = _estimate_cost(model, prompt_tokens, completion_tokens)
        self._total_cost_usd += cost

        # Parse and validate JSON
        try:
            parsed_data = tool_use.input
            parsed = schema.model_validate(parsed_data)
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
