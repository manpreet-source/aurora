"""Fakes for gateway_routing tests: a provider backend with scripted adapters (no network)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import (
    CompletionChunk,
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ProviderKind,
    ProviderOut,
    ProviderStatus,
    Usage,
)
from aurora.errors import UpstreamError
from aurora.gateway_routing import circuit, integrations
from sqlalchemy.orm import Session


class FakeAdapter:
    def __init__(self, kind: ProviderKind = ProviderKind.openai_compatible, models: list[ModelInfo] | None = None):
        self.kind = kind
        self.models = models if models is not None else [ModelInfo(name="m1")]
        self.complete_script: list[Any] = []  # items: Exception | str (text); empty -> "ok"
        self.stream_script: list[Any] = []  # items: Exception | list[str | Exception]
        self.calls = 0
        self.requests: list[CompletionRequest] = []
        self.closed = 0
        self.list_error: Exception | None = None
        self.health_result: tuple[ProviderStatus, str] = (ProviderStatus.healthy, "ok")

    def complete(self, req: CompletionRequest) -> CompletionResult:
        self.calls += 1
        self.requests.append(req)
        item = self.complete_script.pop(0) if self.complete_script else "ok"
        if isinstance(item, Exception):
            raise item
        return CompletionResult(text=item, model=req.model, provider_kind=self.kind,
                                usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
                                simulated=self.kind == ProviderKind.local_fallback)

    def stream(self, req: CompletionRequest) -> Iterator[CompletionChunk]:
        self.calls += 1
        self.requests.append(req)
        item = self.stream_script.pop(0) if self.stream_script else ["a", "b", "c"]
        if isinstance(item, Exception):
            raise item
        adapter = self

        def gen() -> Iterator[CompletionChunk]:
            try:
                for part in item:
                    if isinstance(part, Exception):
                        raise part
                    yield CompletionChunk(delta=part)
                yield CompletionChunk(finish_reason="stop",
                                      usage=Usage(prompt_tokens=7, completion_tokens=3, total_tokens=10))
            finally:
                adapter.closed += 1
        return gen()

    def list_models(self) -> list[ModelInfo]:
        if self.list_error:
            raise self.list_error
        return self.models

    def health(self) -> tuple[ProviderStatus, str]:
        return self.health_result


class FakeBackend:
    def __init__(self) -> None:
        self.providers: dict[uuid.UUID, ProviderOut] = {}
        self.adapters: dict[uuid.UUID, FakeAdapter] = {}

    def add(self, name: str, *, kind: ProviderKind = ProviderKind.openai_compatible,
            base_url: str | None = "http://127.0.0.1:11434/v1", enabled: bool = True,
            adapter: FakeAdapter | None = None) -> tuple[ProviderOut, FakeAdapter]:
        pid = uuid.uuid4()
        sim = kind == ProviderKind.local_fallback
        p = ProviderOut(id=pid, name=name, kind=kind, base_url=base_url, has_api_key=False, default_model=None,
                        enabled=enabled, status=ProviderStatus.healthy, simulated=sim)
        a = adapter or FakeAdapter(kind, [] if sim else None)
        self.providers[pid], self.adapters[pid] = p, a
        return p, a

    def ensure_defaults(self, db: Session, tenant_id: uuid.UUID) -> None:
        return None

    def list_providers(self, db: Session, ctx: AuthContext) -> list[ProviderOut]:
        return list(self.providers.values())

    def get_adapter(self, db: Session, provider_id: uuid.UUID, tenant_id: uuid.UUID) -> FakeAdapter:
        return self.adapters[provider_id]


@pytest.fixture(autouse=True)
def _reset_circuits() -> Iterator[None]:
    circuit.reset_all()
    yield
    circuit.reset_all()
    integrations.set_provider_backend(None)


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    from aurora.gateway_routing import invoke
    monkeypatch.setattr(invoke, "_sleep", lambda s: None)


@pytest.fixture(autouse=True)
def _allow_external(monkeypatch: pytest.MonkeyPatch) -> None:
    """Policy decisions belong to `security`; here external calls are allowed unless a test overrides this."""
    monkeypatch.setattr(integrations, "require_allowed", lambda *a, **k: None)


@pytest.fixture
def backend() -> FakeBackend:
    be = FakeBackend()
    integrations.set_provider_backend(be)
    return be


@pytest.fixture
def upstream_error() -> Callable[[str], UpstreamError]:
    return lambda msg="boom": UpstreamError(msg)
