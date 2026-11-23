"""Integration registry: derives honest status per key; test = live probe + audit. No tables."""

from __future__ import annotations

import importlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import Settings
from ..contracts.common import AuthContext
from ..contracts.gateway import ProviderKind, ProviderOut, ProviderStatus
from ..contracts.integrations import IntegrationOut, IntegrationTestOut
from ..contracts.integrations import IntegrationStatus as S
from ..errors import NotFound
from . import probes
from .probes import ProbeResult

log = logging.getLogger("aurora.integrations")
Prober = Callable[[Session, AuthContext, Settings], ProbeResult]


def _lazy(module: str) -> Any | None:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if exc.name == module:
            return None
        raise


def _providers(db: Session, ctx: AuthContext) -> list[ProviderOut] | None:
    mod = _lazy("aurora.gateway_providers.service")
    if mod is None:
        return None
    return [p for p in mod.list_providers(db, ctx)]


def _aggregate(provs: list[ProviderOut]) -> ProbeResult:
    if not provs:
        return ProbeResult(S.not_configured, "No matching provider is configured")
    healthy = [p for p in provs if p.status == ProviderStatus.healthy]
    degraded = [p for p in provs if p.status == ProviderStatus.degraded]
    down = [p for p in provs if p.status == ProviderStatus.down]
    names = f"{len(healthy)} healthy, {len(degraded)} degraded, {len(down)} down of {len(provs)}"
    if healthy and not degraded and not down:
        return ProbeResult(S.connected, names)
    if healthy or degraded:
        return ProbeResult(S.degraded, names)
    if down:
        return ProbeResult(S.error, names)
    return ProbeResult(S.not_configured, f"{len(provs)} provider(s) configured but never tested")


def _real(ctx_provs: list[ProviderOut] | None) -> list[ProviderOut]:
    return [p for p in ctx_provs or [] if p.kind != ProviderKind.local_fallback and p.enabled]


def _llm(db: Session, ctx: AuthContext, _s: Settings) -> ProbeResult:
    provs = _providers(db, ctx)
    if provs is None:
        return ProbeResult(S.unavailable, "gateway_providers module is not loaded")
    real = _real(provs)
    if not real:
        return ProbeResult(S.not_configured, "Only the simulated local fallback is configured; no real model provider")
    return _aggregate(real)


def _vllm(db: Session, ctx: AuthContext, _s: Settings) -> ProbeResult:
    provs = _providers(db, ctx)
    if provs is None:
        return ProbeResult(S.unavailable, "gateway_providers module is not loaded")
    return _aggregate([p for p in _real(provs) if p.config.get("flavor") == "vllm"])


def _ollama(_db: Session, _ctx: AuthContext, _s: Settings) -> ProbeResult:
    return probes.probe_ollama()


@dataclass(frozen=True)
class Spec:
    key: str
    name: str
    category: str
    capabilities: tuple[str, ...]
    prober: Prober | None  # None -> planned, not testable
    planned_detail: str = ""


REGISTRY: tuple[Spec, ...] = (
    Spec("database", "Application database", "storage", ("persistence",),
         lambda db, _c, _s: probes.probe_database(db)),
    Spec("postgres", "PostgreSQL + pgvector", "storage", ("persistence", "vector_search"),
         lambda db, _c, s: probes.probe_postgres(db, s.database_url)),
    Spec("redis", "Redis", "infra", ("cache",), lambda _d, _c, _s: probes.probe_redis(_redis_url())),
    Spec("object_storage", "Object storage", "storage", (), None,
         "Planned: not implemented in Phase 1 (uploads use local disk)"),
    Spec("llm_providers", "Model providers", "models", ("chat", "completion"), _llm),
    Spec("ollama", "Ollama (local)", "models", ("chat", "local_inference"), _ollama),
    Spec("vllm", "vLLM (self-hosted)", "models", ("chat", "local_inference"), _vllm),
    Spec("docker", "Docker", "infra", ("containers",), lambda _d, _c, _s: probes.probe_docker()),
    Spec("gpu", "GPU", "compute", ("accelerated_inference",), lambda _d, _c, _s: probes.probe_gpu()),
)
_BY_KEY = {s.key: s for s in REGISTRY}


def _redis_url() -> str | None:
    import os
    return os.environ.get("AURORA_REDIS_URL") or None


def _get(key: str) -> Spec:
    spec = _BY_KEY.get(key)
    if spec is None:
        raise NotFound(f"Unknown integration '{key}'")
    return spec


def _run(spec: Spec, db: Session, ctx: AuthContext, settings: Settings) -> tuple[ProbeResult, float]:
    if spec.prober is None:
        return ProbeResult(S.planned, spec.planned_detail), 0.0
    t0 = time.monotonic()
    try:
        r = spec.prober(db, ctx, settings)
    except Exception as exc:
        log.exception("probe %s failed", spec.key)
        r = ProbeResult(S.error, f"Probe crashed: {type(exc).__name__}")
    return r, (time.monotonic() - t0) * 1000


def _out(spec: Spec, r: ProbeResult, at: datetime | None) -> IntegrationOut:
    return IntegrationOut(key=spec.key, name=spec.name, category=spec.category, status=r.status, detail=r.detail,
                          capabilities=list(spec.capabilities), last_checked_at=at, testable=spec.prober is not None)


def get_integration(db: Session, ctx: AuthContext, settings: Settings, key: str) -> IntegrationOut:
    spec = _get(key)
    r, _ = _run(spec, db, ctx, settings)
    return _out(spec, r, utcnow() if spec.prober else None)


def list_integrations(db: Session, ctx: AuthContext, settings: Settings) -> list[IntegrationOut]:
    return [get_integration(db, ctx, settings, s.key) for s in REGISTRY]


def _gate(db: Session, ctx: AuthContext, spec: Spec) -> None:
    """Probes that contact a network host go through the security gate (provider.* policy family)."""
    sec = _lazy("aurora.security.service")
    if sec is None:
        log.warning("security module unavailable; gate skipped for integration test %s", spec.key)
        return
    sec.assert_not_stopped(db, ctx)
    if spec.key in ("ollama", "redis"):
        sec.require_allowed(db, ctx, "provider.test", resource=f"integration:{spec.key}")


def test_integration(db: Session, ctx: AuthContext, settings: Settings, key: str) -> IntegrationTestOut:
    spec = _get(key)
    _gate(db, ctx, spec)
    r, latency = _run(spec, db, ctx, settings)
    now = utcnow()
    ok = r.status in (S.connected, S.degraded)
    aud = _lazy("aurora.audit.service")
    if aud is None:
        log.warning("audit module unavailable; integration.test not recorded")
    else:
        aud.record(db, ctx, "integration.test", resource_type="integration", resource_id=key,
                   outcome="success" if ok else "failure",
                   details={"status": r.status.value, "latency_ms": round(latency, 1)})
    return IntegrationTestOut(key=key, ok=ok, status=r.status, detail=r.detail,
                              latency_ms=round(latency, 1) if spec.prober else None, tested_at=now)


def overview(db: Session, ctx: AuthContext, settings: Settings) -> dict[str, Any]:
    items = list_integrations(db, ctx, settings)
    count = lambda *st: sum(1 for i in items if i.status in st)  # noqa: E731
    return {"connected": count(S.connected), "not_configured": count(S.not_configured, S.planned),
            "unavailable": count(S.unavailable), "degraded_or_error": count(S.degraded, S.error)}
