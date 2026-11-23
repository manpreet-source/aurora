"""Shared HTTP plumbing for adapters: client factory, error mapping, SSE line parsing. Sync httpx only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx

from aurora.errors import Unavailable, UpstreamError

# Tests install an httpx.MockTransport here; production leaves it None (real network).
_transport: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _transport
    _transport = transport


class ProviderError(UpstreamError):
    """Upstream answered with an error (502). `retryable` tells routing whether trying again/elsewhere is sensible."""

    def __init__(self, message: str, *, retryable: bool = False, upstream_status: int | None = None,
                 reason: str = "upstream_error") -> None:
        super().__init__(message, details={"retryable": retryable, "upstream_status": upstream_status,
                                           "reason": reason})
        self.retryable, self.upstream_status, self.reason = retryable, upstream_status, reason


class ProviderUnavailable(Unavailable):
    """Provider could not be reached or timed out (503); always retryable."""

    def __init__(self, message: str, *, reason: str = "unreachable") -> None:
        super().__init__(message, details={"retryable": True, "upstream_status": None, "reason": reason})
        self.retryable, self.upstream_status, self.reason = True, None, reason


def make_client(timeout: float, transport: httpx.BaseTransport | None = None) -> httpx.Client:
    t = transport or _transport
    # Redirects are never followed: a redirect could bounce an authenticated request to another host.
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=min(timeout, 10.0)), transport=t,
                        follow_redirects=False)


def redact(text: str, secret: str | None) -> str:
    return text.replace(secret, "***") if secret and len(secret) >= 4 else text


def _upstream_message(resp: httpx.Response, secret: str | None) -> str:
    try:
        body: Any = resp.json()
    except ValueError:
        body = None
    msg = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            msg = str(err.get("message") or "")
        elif isinstance(err, str):
            msg = err
        else:
            msg = str(body.get("message") or "")
    return redact(msg, secret)[:300]


def raise_for_status(resp: httpx.Response, *, label: str, secret: str | None = None) -> None:
    """Map a non-2xx upstream response to ProviderError. Streaming responses must be read() first."""
    if resp.status_code < 400:
        return
    if resp.is_stream_consumed is False:
        resp.read()
    s = resp.status_code
    detail = _upstream_message(resp, secret)
    suffix = f": {detail}" if detail else ""
    if s in (401, 403):
        raise ProviderError(f"{label}: authentication rejected (HTTP {s}){suffix}", upstream_status=s,
                            reason="auth_rejected")
    if s == 404:
        raise ProviderError(f"{label}: endpoint or model not found (HTTP 404){suffix}", upstream_status=s,
                            reason="not_found")
    if s == 429:
        raise ProviderError(f"{label}: rate limited by upstream{suffix}", retryable=True, upstream_status=s,
                            reason="rate_limited")
    if s >= 500:
        raise ProviderError(f"{label}: upstream server error (HTTP {s}){suffix}", retryable=True,
                            upstream_status=s, reason="server_error")
    raise ProviderError(f"{label}: request rejected (HTTP {s}){suffix}", upstream_status=s, reason="bad_request")


def map_transport_error(exc: httpx.HTTPError, *, label: str) -> ProviderError | ProviderUnavailable:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderUnavailable(f"{label}: request timed out", reason="timeout")
    if isinstance(exc, httpx.ConnectError):
        return ProviderUnavailable(f"{label}: connection failed ({type(exc).__name__})", reason="unreachable")
    if isinstance(exc, httpx.TooManyRedirects) or "redirect" in type(exc).__name__.lower():
        return ProviderError(f"{label}: unexpected redirect refused", reason="redirect")
    return ProviderUnavailable(f"{label}: transport error ({type(exc).__name__})", reason="transport_error")


def parse_json(resp: httpx.Response, *, label: str) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError as exc:
        raise ProviderError(f"{label}: response was not valid JSON", reason="malformed_response") from exc
    if not isinstance(data, dict):
        raise ProviderError(f"{label}: unexpected response shape", reason="malformed_response")
    return data


def iter_sse_data(resp: httpx.Response, *, label: str) -> Iterator[str]:
    """Yield the payload of each `data:` line. Comments/other fields are ignored."""
    try:
        for line in resp.iter_lines():
            if line.startswith("data:"):
                yield line[5:].strip()
    except httpx.HTTPError as exc:
        raise map_transport_error(exc, label=label) from exc


def loads_event(payload: str, *, label: str) -> dict[str, Any]:
    try:
        obj = json.loads(payload)
    except ValueError as exc:
        raise ProviderError(f"{label}: malformed stream event", reason="malformed_response") from exc
    if not isinstance(obj, dict):
        raise ProviderError(f"{label}: malformed stream event", reason="malformed_response")
    return obj
