"""hf_integration service: gated metadata lookups, download PLANS (never executed), endpoint checks."""

from __future__ import annotations

import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import pagination
from ..audit import service as audit
from ..config import Settings
from ..contracts.common import AuthContext, Availability, Page
from ..contracts.gateway import ProviderStatus
from ..contracts.hf_integration import (
    DownloadPlanCreate,
    DownloadPlanOut,
    HFEndpointCheckIn,
    HFEndpointCheckOut,
    HFModelOut,
    HFStatusOut,
)
from ..errors import NotFound
from ..security import service as security
from . import hub
from .adapter import HFInferenceAdapter
from .models import HFDownloadPlan

METADATA_POLICY = "network.external.hf.metadata"
PLAN_POLICY = "hf.download.plan"
MAX_FILES = 500

# Tests install an httpx.MockTransport for the endpoint adapter; None = real network.
_endpoint_transport = None


def set_endpoint_transport(t) -> None:  # noqa: ANN001
    global _endpoint_transport
    _endpoint_transport = t


def _client(settings: Settings) -> hub.HubClient:
    tok = settings.hf_token.get_secret_value() if settings.hf_token else None
    return hub.HubClient(settings.hf_hub_url, tok)


def _gate(db: Session, ctx: AuthContext, client: hub.HubClient, action: str = METADATA_POLICY) -> None:
    security.require_allowed(db, ctx, action, resource=client.host)


def status(settings: Settings) -> HFStatusOut:
    live, last = hub.live_state()
    detail = last or "Never contacted the Hub in this process; live behaviour is unverified"
    if hub._transport is not None:  # noqa: SLF001
        detail = "Using a local stub transport; live behaviour is unverified"
    return HFStatusOut(token_configured=settings.hf_token is not None, availability=hub.availability(),
                       hub_url=settings.hf_hub_url, live_verified=live, detail=detail)


def search(db: Session, ctx: AuthContext, settings: Settings, q: str | None, pipeline_tag: str | None,
           limit: int) -> list[HFModelOut]:
    c = _client(settings)
    _gate(db, ctx, c)
    return c.search(q, pipeline_tag, max(1, min(limit, 100)))


def detail(db: Session, ctx: AuthContext, settings: Settings, repo_id: str) -> HFModelOut:
    c = _client(settings)
    _gate(db, ctx, c)
    return c.detail(repo_id)


def plan_out(p: HFDownloadPlan) -> DownloadPlanOut:
    return DownloadPlanOut(id=p.id, repo_id=p.repo_id, revision=p.revision, status=p.status,
                           estimated_size_bytes=p.estimated_size_bytes, files=list(p.files or []),
                           licence_warnings=list(p.licence_warnings or []), approval_id=p.approval_id,
                           created_at=p.created_at)


def create_plan(db: Session, ctx: AuthContext, settings: Settings, body: DownloadPlanCreate) -> DownloadPlanOut:
    c = _client(settings)
    _gate(db, ctx, c)
    security.require_allowed(db, ctx, PLAN_POLICY, resource=body.repo_id)
    raw = c.raw_detail(body.repo_id, body.revision)  # metadata only; raises Unavailable/NotFound, never fabricates
    model = hub.parse_model(raw, c.hub_url)
    files = [str(s["rfilename"]) for s in raw.get("siblings") or [] if isinstance(s, dict) and s.get("rfilename")]
    p = HFDownloadPlan(
        tenant_id=ctx.tenant_id, repo_id=body.repo_id, revision=body.revision, purpose=body.purpose, status="planned",
        estimated_size_bytes=model.size_bytes, files=files[:MAX_FILES], licence_warnings=model.licence_warnings,
        created_by=ctx.user_id)
    db.add(p)
    db.flush()
    audit.record(db, ctx, "hf.download_plan.create", resource_type="hf_download_plan", resource_id=p.id,
                 details={"repo_id": body.repo_id, "revision": body.revision, "downloaded": False})
    db.commit()
    return plan_out(p)


def list_plans(db: Session, ctx: AuthContext, limit: int | None, cursor: str | None) -> Page[DownloadPlanOut]:
    stmt = select(HFDownloadPlan).where(HFDownloadPlan.tenant_id == ctx.tenant_id)
    rows, nxt = pagination.paginate(db, stmt, HFDownloadPlan, limit=limit, cursor=cursor)
    return Page[DownloadPlanOut](items=[plan_out(r) for r in rows], next_cursor=nxt)


def get_plan(db: Session, ctx: AuthContext, plan_id: uuid.UUID) -> DownloadPlanOut:
    p = db.execute(select(HFDownloadPlan).where(HFDownloadPlan.id == plan_id,
                                                HFDownloadPlan.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Download plan not found")
    return plan_out(p)


def check_endpoint(db: Session, ctx: AuthContext, settings: Settings, body: HFEndpointCheckIn) -> HFEndpointCheckOut:
    # Never attach the server-wide HF token to a caller-supplied host (user-deployable *.hf.space etc.).
    adapter = HFInferenceAdapter(body.base_url, None, transport=_endpoint_transport)
    security.require_allowed(db, ctx, METADATA_POLICY, resource=adapter.base_url.split("/")[2])
    t0 = time.perf_counter()
    st, msg = adapter.health()
    ms = (time.perf_counter() - t0) * 1000
    avail = {ProviderStatus.healthy: Availability.available, ProviderStatus.degraded: Availability.unverified}.get(
        st, Availability.unavailable)
    audit.record(db, ctx, "hf.endpoint.check", resource_type="hf_endpoint", resource_id=None,
                 details={"host": adapter.base_url.split("/")[2], "model": body.model, "availability": avail.value})
    db.commit()
    return HFEndpointCheckOut(availability=avail, detail=msg, latency_ms=round(ms, 2))
