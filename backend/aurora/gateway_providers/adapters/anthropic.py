"""Anthropic Messages API adapter (/v1/messages incl. streaming, /v1/models)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx

from aurora.contracts.gateway import (
    ChatMessage,
    CompletionChunk,
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ProviderKind,
    ProviderStatus,
    Usage,
)

from .http import (
    ProviderError,
    ProviderUnavailable,
    iter_sse_data,
    loads_event,
    make_client,
    map_transport_error,
    parse_json,
    raise_for_status,
    redact,
)
from .openai_compatible import TOOL_PREFIX

DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_VERSION = "2023-06-01"


def to_anthropic(messages: list[ChatMessage]) -> tuple[str | None, list[dict[str, str]]]:
    """System messages are hoisted into `system`; consecutive same-role turns are merged (API requires alternation)."""
    system: list[str] = []
    turns: list[dict[str, str]] = []
    for m in messages:
        if m.role == "system":
            system.append(m.content)
            continue
        role = "assistant" if m.role == "assistant" else "user"
        text = TOOL_PREFIX + m.content if m.role == "tool" else m.content
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += "\n\n" + text
        else:
            turns.append({"role": role, "content": text})
    return ("\n\n".join(system) or None), turns


def map_stop(reason: str | None) -> str:
    return "length" if reason == "max_tokens" else "stop"


class AnthropicAdapter:
    kind = ProviderKind.anthropic

    def __init__(self, base_url: str | None = None, api_key: str | None = None, *,
                 config: dict[str, Any] | None = None, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._key = api_key
        self.config = config or {}
        self._transport = transport
        self.label = "anthropic provider"
        self.last_models_found: int | None = None

    def _timeout(self, req: CompletionRequest) -> float:
        cap = self.config.get("timeout_seconds")
        return min(req.timeout_seconds, float(cap)) if cap else req.timeout_seconds

    def _headers(self) -> dict[str, str]:
        h = {"content-type": "application/json", "anthropic-version": str(self.config.get("anthropic_version",
                                                                                          DEFAULT_VERSION))}
        if self._key:
            h["x-api-key"] = self._key
        return h

    def _body(self, req: CompletionRequest, *, stream: bool) -> dict[str, Any]:
        system, turns = to_anthropic(req.messages)
        body: dict[str, Any] = {"model": req.model, "messages": turns, "max_tokens": req.max_tokens,
                                "temperature": min(max(req.temperature, 0.0), 1.0), "stream": stream}
        if system:
            body["system"] = system
        if req.stop:
            body["stop_sequences"] = req.stop
        return body

    def _require_key(self) -> None:
        if not self._key and self.base_url == DEFAULT_BASE_URL:
            raise ProviderError(f"{self.label}: no API key configured", reason="auth_missing")

    def complete(self, req: CompletionRequest) -> CompletionResult:
        self._require_key()
        started = time.monotonic()
        try:
            with make_client(self._timeout(req), self._transport) as client:
                resp = client.post(f"{self.base_url}/v1/messages", headers=self._headers(),
                                   json=self._body(req, stream=False))
        except httpx.HTTPError as exc:
            raise map_transport_error(exc, label=self.label) from exc
        raise_for_status(resp, label=self.label, secret=self._key)
        data = parse_json(resp, label=self.label)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError(f"{self.label}: response had no content", reason="malformed_response")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        u = data.get("usage") or {}
        p, c = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
        return CompletionResult(
            text=text, finish_reason=map_stop(data.get("stop_reason")), model=str(data.get("model") or req.model),
            usage=Usage(prompt_tokens=p, completion_tokens=c, total_tokens=p + c,
                        latency_ms=(time.monotonic() - started) * 1000),
            provider_kind=self.kind)

    def stream(self, req: CompletionRequest) -> Iterator[CompletionChunk]:
        self._require_key()
        started = time.monotonic()
        p = c = 0
        stop: str | None = None
        try:
            with make_client(self._timeout(req), self._transport) as client, client.stream(
                    "POST", f"{self.base_url}/v1/messages", headers=self._headers(),
                    json=self._body(req, stream=True)) as resp:
                raise_for_status(resp, label=self.label, secret=self._key)
                for payload in iter_sse_data(resp, label=self.label):
                    ev = loads_event(payload, label=self.label)
                    t = ev.get("type")
                    if t == "message_start":
                        p = int(((ev.get("message") or {}).get("usage") or {}).get("input_tokens") or 0)
                    elif t == "content_block_delta":
                        d = ev.get("delta") or {}
                        if d.get("type") == "text_delta" and d.get("text"):
                            yield CompletionChunk(delta=d["text"])
                    elif t == "message_delta":
                        stop = (ev.get("delta") or {}).get("stop_reason") or stop
                        c = int((ev.get("usage") or {}).get("output_tokens") or c)
                    elif t == "error":
                        err = ev.get("error") or {}
                        kind = str(err.get("type") or "error")
                        raise ProviderError(f"{self.label}: stream error ({kind})",
                                            retryable=kind in ("overloaded_error", "api_error"),
                                            reason="stream_error")
                    elif t == "message_stop":
                        break
        except httpx.HTTPError as exc:
            raise map_transport_error(exc, label=self.label) from exc
        yield CompletionChunk(finish_reason=map_stop(stop), usage=Usage(
            prompt_tokens=p, completion_tokens=c, total_tokens=p + c,
            latency_ms=(time.monotonic() - started) * 1000))

    def list_models(self) -> list[ModelInfo]:
        self._require_key()
        out: dict[str, ModelInfo] = {}
        after: str | None = None
        for _ in range(10):  # bounded pagination
            params: dict[str, str | int] = {"limit": 100}
            if after:
                params["after_id"] = after
            try:
                with make_client(10.0, self._transport) as client:
                    resp = client.get(f"{self.base_url}/v1/models", headers=self._headers(), params=params)
            except httpx.HTTPError as exc:
                raise map_transport_error(exc, label=self.label) from exc
            raise_for_status(resp, label=self.label, secret=self._key)
            data = parse_json(resp, label=self.label)
            items = data.get("data")
            if not isinstance(items, list):
                raise ProviderError(f"{self.label}: /v1/models response had no `data` list",
                                    reason="malformed_response")
            for it in items:
                if isinstance(it, dict) and it.get("id"):
                    ctx = it.get("max_input_tokens")
                    out[str(it["id"])] = ModelInfo(name=str(it["id"]), capabilities=["chat"],
                                                   context_window=ctx if isinstance(ctx, int) else None)
            after = data.get("last_id")
            if not data.get("has_more") or not after:
                break
        self.last_models_found = len(out)
        return sorted(out.values(), key=lambda m: m.name)

    def health(self) -> tuple[ProviderStatus, str]:
        if not self._key and self.base_url == DEFAULT_BASE_URL:
            return ProviderStatus.unconfigured, "no API key configured"
        try:
            n = len(self.list_models())
        except ProviderUnavailable as exc:
            return ProviderStatus.down, redact(exc.message, self._key)
        except ProviderError as exc:
            return ProviderStatus.down, redact(exc.message, self._key)
        return ProviderStatus.healthy, f"reachable; {n} model(s) listed"
