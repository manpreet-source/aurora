"""First-class vLLM provider: OpenAI-compatible adapter plus vLLM's own `/health` probe and `/v1/models` discovery.

Never claims a real vLLM was contacted unless the probes actually succeeded. Redirects are never followed
(`make_client`), same SSRF posture as the base adapter.
"""

from __future__ import annotations

import httpx

from aurora.contracts.gateway import ProviderStatus

from .http import make_client, map_transport_error, redact
from .openai_compatible import OpenAICompatibleAdapter

ISOLATION_WARNING = ("Network isolation required: vLLM's --api-key only protects /v1/*; endpoints such as /health, "
                     "/metrics and others stay open. Bind to a private interface or firewall it; never expose it.")


class VllmAdapter(OpenAICompatibleAdapter):
    def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        super().__init__(*args, **kwargs)
        self.label = "vLLM provider"

    @property
    def server_root(self) -> str:
        """`/health` lives at the server root, not under `/v1`."""
        return self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url

    def probe_health_endpoint(self) -> tuple[bool | None, str]:
        """GET /health. (True, ..) = 200; (False, ..) = unreachable/unhealthy; (None, ..) = 404 (not a vLLM server
        or a proxy that hides it), so the caller falls back to /models alone."""
        try:
            with make_client(5.0, self._transport) as client:
                resp = client.get(f"{self.server_root}/health")
        except httpx.HTTPError as exc:
            return False, redact(map_transport_error(exc, label=self.label).message, self._key)
        if resp.status_code == 200:
            return True, "/health ok"
        if resp.status_code == 404:
            return None, "/health not found"
        return False, f"/health returned HTTP {resp.status_code}"

    def health(self) -> tuple[ProviderStatus, str]:
        ok, health_detail = self.probe_health_endpoint()
        if ok is False:
            return ProviderStatus.down, f"{health_detail}. {ISOLATION_WARNING}"
        status, detail = super().health()
        if ok is None and status == ProviderStatus.healthy:
            status, detail = ProviderStatus.degraded, f"{health_detail}; {detail}"
        elif ok:
            detail = f"{health_detail}; {detail}"
        return status, f"{detail}. {ISOLATION_WARNING}"
