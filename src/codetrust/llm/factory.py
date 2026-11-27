"""LLM Client Factory for CodeTrust.

Creates the appropriate LLM client based on configuration.
"""

from __future__ import annotations

from codetrust.config import get_settings
from codetrust.llm.anthropic_client import AnthropicClient
from codetrust.llm.openai_client import OpenAICompatibleClient
from codetrust.llm.protocol import LLMClient, LLMError


def create_llm_client() -> LLMClient:
    """Create an LLM client based on the configured provider.

    Supported providers:
    - "anthropic": Anthropic API (forced tool-use for structured output)
    - "openai": OpenAI API (json_schema structured output)
    - "openai_compatible": OpenAI-compatible API (e.g., NVIDIA NIM)

    Returns:
        LLMClient implementation

    Raises:
        LLMError: If provider is unknown or configuration is invalid
    """
    settings = get_settings()
    provider = settings.llm_provider.lower()

    if provider == "anthropic":
        return AnthropicClient(
            timeout_s=settings.llm_call_timeout_s,
            max_retries=settings.llm_max_repair_retries + 1,  # +1 for initial attempt
        )
    elif provider in ("openai", "openai_compatible"):
        if not settings.llm_base_url and provider == "openai_compatible":
            raise LLMError("LLM_BASE_URL required for openai_compatible provider")
        return OpenAICompatibleClient(
            base_url=settings.llm_base_url,
            timeout_s=settings.llm_call_timeout_s,
            max_retries=settings.llm_max_repair_retries + 1,
        )
    else:
        raise LLMError(f"Unknown LLM provider: {provider}. Supported: anthropic, openai, openai_compatible")


__all__ = ["create_llm_client"]
