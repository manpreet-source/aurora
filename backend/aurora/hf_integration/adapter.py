"""HF Inference Endpoint adapter: dedicated endpoints / TGI expose an OpenAI-compatible API, so this reuses the gateway
adapter with an HF label. Live behaviour is UNVERIFIED (only exercised against local stubs)."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

import httpx

from ..errors import ValidationFailed
from ..gateway_providers.adapters import OpenAICompatibleAdapter

ALLOWED_HOST_SUFFIXES = (".huggingface.cloud", ".endpoints.huggingface.cloud", ".hf.space", ".huggingface.co")
ALLOWED_HOSTS = ("huggingface.co", "router.huggingface.co", "api-inference.huggingface.co")


def validate_endpoint_url(url: str) -> str:
    """HTTPS only, HF-owned hosts only (SSRF guard). Returns the normalised URL."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        raise ValidationFailed("endpoint must be an https URL without credentials", details={"field": "base_url"})
    if host not in ALLOWED_HOSTS and not host.endswith(ALLOWED_HOST_SUFFIXES):
        raise ValidationFailed("endpoint host is not a Hugging Face host", details={"field": "base_url", "host": host})
    return url.strip().rstrip("/")


class HFInferenceAdapter(OpenAICompatibleAdapter):
    def __init__(self, base_url: str, token: str | None = None, *, config: dict[str, Any] | None = None,
                 transport: httpx.BaseTransport | None = None) -> None:
        super().__init__(validate_endpoint_url(base_url), token, config=config, transport=transport)
        self.label = "Hugging Face inference endpoint"
