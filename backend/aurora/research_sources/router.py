"""research_sources routes (docs/CONTRACT.md, research_sources table)."""

from __future__ import annotations

import importlib
import threading
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..config import Settings
from ..contracts.common import AuthContext, Availability
from ..contracts.research_sources import (
    SourceError,
    SourceHealth,
    SourceName,
    SourceRecord,
    SourceSearchIn,
    SourceSearchOut,
    SourceStatus,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import AppError, NotFound, ValidationFailed
from ..registry import get_plugin, register_plugin
from .arxiv import ArxivSource
from .crossref import CrossrefSource
from .models import SourceQuery

router = APIRouter(tags=["research_sources"])
_read = require_permissions("research:read")
_source = require_permissions("research:source")
_lock = threading.Lock()

_STATUS_HTTP = {SourceStatus.offline: (503, "unavailable"), SourceStatus.disabled: (503, "unavailable"),
                SourceStatus.rate_limited: (429, "rate_limited"), SourceStatus.blocked: (403, "egress_blocked"),
                SourceStatus.error: (502, "upstream_error")}


class SourceUnavailable(AppError):
    pass


def _build(name: str, settings: Settings) -> Any | None:
    kw: dict[str, Any] = {"allowlist": settings.research_egress_allowlist,
                          "cache_ttl": float(settings.research_cache_ttl_seconds),
                          "contact_email": settings.research_contact_email}
    if name == "arxiv":
        return ArxivSource(**kw)
    if name == "crossref":
        return CrossrefSource(**kw)
    try:  # part B (openalex, pubmed) is optional: it may expose `build_source(**kw)`
        mod = importlib.import_module(f"aurora.research_sources.{name}")
        return mod.build_source(**kw) if hasattr(mod, "build_source") else None
    except Exception:
        return None


def get_sources(request: Request) -> dict[str, Any]:
    """Adapters by name. Cached on app.state (tests may pre-seed `app.state.research_sources` with stub transports)."""
    app = request.app
    with _lock:
        srcs: dict[str, Any] | None = getattr(app.state, "research_sources", None)
        if srcs is None:
            srcs = {}
            app.state.research_sources = srcs
        for n in SourceName:
            if n.value in srcs:
                continue
            impl = get_plugin("research_source", n.value) or _build(n.value, app.state.settings)
            if impl is not None:
                srcs[n.value] = impl
                if get_plugin("research_source", n.value) is None:
                    register_plugin("research_source", n.value, impl)
        return srcs


def _log(db: Session, ctx: AuthContext, kind: str, query: str, sources: list[str], count: int,
         statuses: dict[str, str]) -> None:
    db.add(SourceQuery(user_id=ctx.user_id, kind=kind, query=query[:500], sources=sources, result_count=count,
                       statuses=statuses))
    audit.record(db, ctx, f"research.source.{kind}", resource_type="research_source",
                 details={"query": query[:200], "sources": sources, "result_count": count, "statuses": statuses})


@router.get("/research/sources", response_model=list[SourceHealth])
def list_sources(request: Request, ctx: AuthContext = Depends(_read)) -> list[SourceHealth]:
    srcs = get_sources(request)
    out: list[SourceHealth] = []
    for n in SourceName:
        s = srcs.get(n.value)
        if s is None:
            out.append(SourceHealth(source=n, availability=Availability.unavailable, rate_limit_per_second=0.0,
                                    detail="adapter not installed in this deployment"))
        else:
            out.append(s.health())
    return out


@router.post("/research/sources/search", response_model=SourceSearchOut)
def search_sources(body: SourceSearchIn, request: Request, ctx: AuthContext = Depends(_source),
                   db: Session = Depends(get_tenant_db)) -> SourceSearchOut:
    if body.year_from and body.year_to and body.year_from > body.year_to:
        raise ValidationFailed("year_from must be <= year_to")
    srcs = get_sources(request)
    results: list[SourceRecord] = []
    errors: list[SourceError] = []
    cached: list[SourceName] = []
    statuses: dict[str, str] = {}
    for n in dict.fromkeys(body.sources):
        s = srcs.get(n.value)
        if s is None:
            errors.append(SourceError(source=n, status=SourceStatus.disabled, detail="adapter not installed"))
            statuses[n.value] = SourceStatus.disabled.value
            continue
        if not body.use_cache and hasattr(s, "cache"):
            s.cache.clear()
        r = s.search(body.query, limit=body.limit, year_from=body.year_from, year_to=body.year_to)
        statuses[n.value] = r.status.value
        if r.status in (SourceStatus.ok, SourceStatus.cached):
            results.extend(r.records)
            if r.status == SourceStatus.cached:
                cached.append(n)
        else:
            errors.append(SourceError(source=n, status=r.status, detail=r.detail,
                                      retry_after_seconds=_retry_after_of(s)
                                      if r.status == SourceStatus.rate_limited else None))
    _log(db, ctx, "search", body.query, [n.value for n in body.sources], len(results), statuses)
    return SourceSearchOut(query=body.query, results=results, errors=errors, from_cache=cached)


def _retry_after_of(s: object) -> float | None:
    fn = getattr(s, "retry_after_seconds", None)
    if callable(fn):
        return float(fn())
    return getattr(getattr(s, "limiter", None), "interval", None)


@router.get("/research/sources/lookup", response_model=SourceRecord)
def lookup(request: Request, source: SourceName, external_id: str = Query(min_length=1, max_length=300),
           ctx: AuthContext = Depends(_source), db: Session = Depends(get_tenant_db)) -> SourceRecord:
    s = get_sources(request).get(source.value)
    if s is None:
        raise SourceUnavailable("adapter not installed in this deployment", code="unavailable",
                                details={"source": source.value}) from None
    if hasattr(s, "get_with_status"):
        rec, status, detail = s.get_with_status(external_id)
    else:  # third-party adapter: protocol only
        rec = s.get(external_id)
        status, detail = SourceStatus.ok, ""
    _log(db, ctx, "lookup", f"{source.value}:{external_id}", [source.value], 1 if rec else 0, {source.value: status.value})
    if rec is not None:
        return rec
    if status in _STATUS_HTTP:
        code_status, code = _STATUS_HTTP[status]
        err = SourceUnavailable(f"{source.value}: {status.value}. {detail}".strip(), code=code,
                                details={"source": source.value, "status": status.value})
        err.status_code = code_status
        raise err
    raise NotFound(detail or "record not found", details={"source": source.value, "external_id": external_id})
