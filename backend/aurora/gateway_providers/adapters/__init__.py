"""Adapter implementations of contracts.gateway.ProviderAdapter."""

from .anthropic import AnthropicAdapter
from .http import ProviderError, ProviderUnavailable, set_transport
from .local_fallback import LocalFallbackAdapter
from .openai_compatible import OpenAICompatibleAdapter
from .vllm import ISOLATION_WARNING, VllmAdapter

__all__ = ["ISOLATION_WARNING", "VllmAdapter", "AnthropicAdapter", "LocalFallbackAdapter", "OpenAICompatibleAdapter", "ProviderError",
           "ProviderUnavailable", "set_transport"]
