"""Registry, discovery, routing policy, route planning, usage reporting. All DB access for the module lives here."""

from __future__ import annotations

import ipaddress
import math
import time
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aurora.clock import utcnow
from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import (
    CircuitOut,
    DiscoveryOut,
    ModelCreate,
    ModelOut,
    ModelUpdate,
    ProviderKind,
    ProviderOut,
    ProviderStatus,
    ProviderTestOut,
    ResolveIn,
    RouteDecision,
    RoutingPolicyOut,
    RoutingPolicyUpdate,
    RoutingStrategy,
    UsageBucket,
    UsageSummary,
)
from aurora.contracts.system import UsagePoint
from aurora.db import tenant_filter
from aurora.errors import BadRequest, Conflict, NotFound, Unavailable, ValidationFailed

from . import circuit, integrations
from .models import GatewayModel, RoutingPolicy, UsageRow

# task category -> capabilities a model must have. Unknown categories only need "chat".
TASK_CAPABILITIES: dict[str, list[str]] = {
    "chat": ["chat"], "summarize": ["chat"], "extract": ["chat"], "code": ["chat"], "reasoning": ["chat"],
    "embedding": ["embedding"], "vision": ["vision"],
}
_UNLISTED = 10**6


class ModelOutExt(ModelOut):
    """ModelOut plus registry metadata. Additive fields only (None/empty = unknown, never guessed)."""

    version: str | None = None
    licence: str | None = None
    deployment_type: str = "cloud"
    quantisation: str | None = None
    resources: dict[str, Any] = {}
    evals: dict[str, Any] = {}
    status: str = "active"


# ---- providers ---------------------------------------------------------------------------------------------
def _provider_map(db: Session, ctx: AuthContext) -> dict[uuid.UUID, ProviderOut]:
    return {p.id: p for p in integrations.providers().list_providers(db, ctx)}


def deployment_of(p: ProviderOut) -> str:
    """simulated | local | cloud. Loopback / private-LAN / single-label hosts are 'local'; operator override via
    provider config {"deployment": "local"|"cloud"}."""
    if p.kind == ProviderKind.local_fallback or p.simulated:
        return "simulated"
    override = (p.config or {}).get("deployment")
    if override in ("local", "cloud"):
        return str(override)
    if p.kind == ProviderKind.anthropic or not p.base_url:
        return "cloud"
    host = (urlparse(p.base_url).hostname or "").lower()
    try:
        ip = ipaddress.ip_address(host)
        return "local" if (ip.is_loopback or ip.is_private) else "cloud"
    except ValueError:
        pass
    if host == "localhost" or host.endswith((".local", ".internal", ".lan")) or "." not in host:
        return "local"
    return "cloud"


def ensure_defaults(db: Session, ctx: AuthContext) -> None:
    """Make sure providers are seeded and the deterministic fallback has its (builtin, simulated) registry row."""
    tenant_id = ctx.tenant_id
    be = integrations.providers()
    be.ensure_defaults(db, tenant_id)
    for p in be.list_providers(db, ctx):
        if p.kind != ProviderKind.local_fallback:
            continue
        exists = db.execute(tenant_filter(select(GatewayModel.id).where(
            GatewayModel.provider_id == p.id, GatewayModel.source == "builtin"), GatewayModel, tenant_id)
        ).first()
        if exists:
            continue
        for info in be.get_adapter(db, p.id, ctx.tenant_id).list_models():
            db.add(GatewayModel(tenant_id=tenant_id, provider_id=p.id, provider_name=p.name,
                                provider_kind=p.kind.value, name=info.name, display_name=f"{info.name} (simulated)",
                                capabilities=list(info.capabilities), context_window=info.context_window,
                                simulated=True, source="builtin", deployment_type="simulated",
                                discovered_at=utcnow()))
        db.flush()


# ---- model registry ----------------------------------------------------------------------------------------
def _health(db: Session, tenant_id: uuid.UUID, row: GatewayModel, p: ProviderOut | None) -> ProviderStatus:
    if p is None or not p.enabled:
        return ProviderStatus.unconfigured
    if circuit.is_open(db, tenant_id, row.provider_id):
        return ProviderStatus.down
    return p.status


def to_out(db: Session, tenant_id: uuid.UUID, row: GatewayModel, pmap: dict[uuid.UUID, ProviderOut]) -> ModelOutExt:
    p = pmap.get(row.provider_id)
    return ModelOutExt(
        id=row.id, provider_id=row.provider_id, provider_name=p.name if p else row.provider_name, name=row.name,
        display_name=row.display_name, capabilities=list(row.capabilities or []), context_window=row.context_window,
        input_cost_per_1k=row.input_cost_per_1k, output_cost_per_1k=row.output_cost_per_1k, enabled=row.enabled,
        simulated=row.simulated, source=row.source,  # type: ignore[arg-type]
        health=_health(db, tenant_id, row, p), discovered_at=row.discovered_at, version=row.version,
        licence=row.licence, deployment_type=deployment_of(p) if p else row.deployment_type,
        quantisation=row.quantisation, resources=dict(row.resources or {}), evals=dict(row.evals or {}),
        status=row.status)


def _get_row(db: Session, ctx: AuthContext, model_id: uuid.UUID) -> GatewayModel:
    row = db.execute(tenant_filter(select(GatewayModel).where(GatewayModel.id == model_id), GatewayModel,
                                   ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Model not found")
    return row


def list_models(db: Session, ctx: AuthContext, *, provider_id: uuid.UUID | None = None,
                enabled: bool | None = None, capability: str | None = None) -> list[ModelOutExt]:
    ensure_defaults(db, ctx)
    stmt = tenant_filter(select(GatewayModel), GatewayModel, ctx.tenant_id)
    if provider_id:
        stmt = stmt.where(GatewayModel.provider_id == provider_id)
    if enabled is not None:
        stmt = stmt.where(GatewayModel.enabled == enabled)
    rows = db.execute(stmt.order_by(GatewayModel.provider_name, GatewayModel.name)).scalars().all()
    if capability:
        rows = [r for r in rows if capability in (r.capabilities or [])]
    pmap = _provider_map(db, ctx)
    return [to_out(db, ctx.tenant_id, r, pmap) for r in rows]


def create_model(db: Session, ctx: AuthContext, body: ModelCreate) -> ModelOutExt:
    pmap = _provider_map(db, ctx)
    p = pmap.get(body.provider_id)
    if p is None:
        raise ValidationFailed("Unknown provider", details={"field": "provider_id"})
    name = body.name.strip()
    if not name:
        raise ValidationFailed("Model name must not be empty", details={"field": "name"})
    dup = db.execute(tenant_filter(select(GatewayModel.id).where(
        GatewayModel.provider_id == p.id, GatewayModel.name == name), GatewayModel, ctx.tenant_id)).first()
    if dup:
        raise Conflict("Model already registered for this provider")
    row = GatewayModel(tenant_id=ctx.tenant_id, provider_id=p.id, provider_name=p.name, provider_kind=p.kind.value,
                       name=name, display_name=body.display_name or name,
                       capabilities=_clean_caps(body.capabilities), context_window=body.context_window,
                       input_cost_per_1k=body.input_cost_per_1k, output_cost_per_1k=body.output_cost_per_1k,
                       simulated=p.simulated, source="manual", deployment_type=deployment_of(p))
    _validate_numbers(row)
    db.add(row)
    db.flush()
    integrations.audit(db, ctx, "model.create", resource_type="model", resource_id=row.id,
                       details={"name": name, "provider_id": str(p.id)})
    return to_out(db, ctx.tenant_id, row, pmap)


def update_model(db: Session, ctx: AuthContext, model_id: uuid.UUID, body: ModelUpdate) -> ModelOutExt:
    row = _get_row(db, ctx, model_id)
    changes = body.model_dump(exclude_unset=True)
    if "capabilities" in changes and changes["capabilities"] is not None:
        changes["capabilities"] = _clean_caps(changes["capabilities"])
    for k, v in changes.items():
        if v is None and k in ("enabled", "capabilities", "input_cost_per_1k", "output_cost_per_1k"):
            continue
        if k == "display_name" and v is not None and not v.strip():
            raise ValidationFailed("display_name must not be empty", details={"field": k})
        setattr(row, k, v)
    _validate_numbers(row)
    db.flush()
    integrations.audit(db, ctx, "model.update", resource_type="model", resource_id=row.id,
                       details={"fields": sorted(changes)})
    return to_out(db, ctx.tenant_id, row, _provider_map(db, ctx))


def delete_model(db: Session, ctx: AuthContext, model_id: uuid.UUID) -> None:
    row = _get_row(db, ctx, model_id)
    if row.source == "builtin":
        raise Conflict("Built-in models cannot be removed; disable them instead")
    pol = _policy_row(db, ctx.tenant_id)
    if pol.default_model_id == row.id:
        pol.default_model_id = None
    pol.preference = [m for m in (pol.preference or []) if m != str(row.id)]
    db.delete(row)
    db.flush()
    integrations.audit(db, ctx, "model.delete", resource_type="model", resource_id=model_id,
                       details={"name": row.name})


def purge_provider(db: Session, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> dict[str, int]:
    """Remove a deleted provider's models and circuit rows and clear policy references to them.

    Usage rows are kept (historical, they carry name snapshots)."""
    from .models import CircuitRow
    models = list(db.execute(tenant_filter(select(GatewayModel).where(GatewayModel.provider_id == provider_id),
                                           GatewayModel, tenant_id)).scalars())
    ids = {m.id for m in models}
    pol = _policy_row(db, tenant_id)
    if pol.default_model_id in ids:
        pol.default_model_id = None
    pol.preference = [m for m in (pol.preference or []) if m not in {str(i) for i in ids}]
    for m in models:
        db.delete(m)
    circuits = list(db.execute(tenant_filter(select(CircuitRow).where(CircuitRow.provider_id == provider_id),
                                             CircuitRow, tenant_id)).scalars())
    for c in circuits:
        db.delete(c)
    db.flush()
    return {"models": len(models), "circuits": len(circuits)}


def _clean_caps(caps: list[str]) -> list[str]:
    out = sorted({c.strip().lower() for c in caps if c and c.strip()})
    if not out:
        raise ValidationFailed("At least one capability is required", details={"field": "capabilities"})
    return out


def _validate_numbers(row: GatewayModel) -> None:
    if row.input_cost_per_1k < 0 or row.output_cost_per_1k < 0:
        raise ValidationFailed("Costs must be >= 0")
    if row.context_window is not None and row.context_window <= 0:
        raise ValidationFailed("context_window must be > 0", details={"field": "context_window"})


def discover(db: Session, ctx: AuthContext) -> DiscoveryOut:
    """Ask every enabled provider's adapter for its models. Failures are reported per provider, never hidden."""
    ensure_defaults(db, ctx)
    be = integrations.providers()
    added = updated = checked = 0
    errors: list[dict[str, str]] = []
    for p in be.list_providers(db, ctx):
        if not p.enabled or p.kind == ProviderKind.local_fallback:
            continue
        checked += 1
        try:
            infos = be.get_adapter(db, p.id, ctx.tenant_id).list_models()
        except Exception as exc:  # noqa: BLE001 - reported to the caller, adapter failures are provider-specific
            errors.append({"provider": p.name, "error": _safe_err(exc)})
            continue
        now = utcnow()
        for info in infos:
            row = db.execute(tenant_filter(select(GatewayModel).where(
                GatewayModel.provider_id == p.id, GatewayModel.name == info.name), GatewayModel, ctx.tenant_id)
            ).scalar_one_or_none()
            if row is None:
                db.add(GatewayModel(
                    tenant_id=ctx.tenant_id, provider_id=p.id, provider_name=p.name, provider_kind=p.kind.value,
                    name=info.name, display_name=info.name, capabilities=_clean_caps(info.capabilities or ["chat"]),
                    context_window=info.context_window, input_cost_per_1k=info.input_cost_per_1k,
                    output_cost_per_1k=info.output_cost_per_1k, simulated=p.simulated, source="discovered",
                    discovered_at=now, deployment_type=deployment_of(p)))
                added += 1
            elif row.source == "discovered":
                row.capabilities = _clean_caps(info.capabilities or ["chat"])
                row.context_window = info.context_window or row.context_window
                if info.input_cost_per_1k or info.output_cost_per_1k:
                    row.input_cost_per_1k, row.output_cost_per_1k = info.input_cost_per_1k, info.output_cost_per_1k
                row.discovered_at = now
                updated += 1
        db.flush()
    integrations.audit(db, ctx, "model.discover", resource_type="model",
                       details={"providers_checked": checked, "added": added, "updated": updated,
                                "errors": len(errors)})
    return DiscoveryOut(providers_checked=checked, models_added=added, models_updated=updated, errors=errors)


def test_model(db: Session, ctx: AuthContext, model_id: uuid.UUID) -> ProviderTestOut:
    """Non-spending connectivity test: provider health + is the model actually listed by the provider."""
    row = _get_row(db, ctx, model_id)
    p = _provider_map(db, ctx).get(row.provider_id)
    if p is None or not p.enabled:
        raise Conflict("Provider is missing or disabled")
    adapter = integrations.providers().get_adapter(db, p.id, ctx.tenant_id)
    t0 = time.perf_counter()
    try:
        status, detail = adapter.health()
        names = [m.name for m in adapter.list_models()]
    except Exception as exc:  # noqa: BLE001 - returned as a failed test result
        ok, status, detail, found = False, ProviderStatus.down, f"Test failed: {_safe_err(exc)}", None
    else:
        listed = row.name in names
        ok = status in (ProviderStatus.healthy, ProviderStatus.degraded) and listed
        found = len(names)
        if not listed:
            detail = f"{detail}; model '{row.name}' is not listed by the provider".lstrip("; ")
    latency = (time.perf_counter() - t0) * 1000
    integrations.audit(db, ctx, "provider.test", resource_type="model", resource_id=row.id,
                       outcome="success" if ok else "failure", details={"provider": p.name})
    return ProviderTestOut(ok=ok, status=status, detail=detail, latency_ms=round(latency, 1), models_found=found)


def _safe_err(exc: Exception) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return f"{type(exc).__name__}: {msg}"[:200]


# ---- routing policy ----------------------------------------------------------------------------------------
def _policy_row(db: Session, tenant_id: uuid.UUID) -> RoutingPolicy:
    row = db.execute(tenant_filter(select(RoutingPolicy), RoutingPolicy, tenant_id)).scalar_one_or_none()
    if row is None:
        row = RoutingPolicy(tenant_id=tenant_id, strategy=RoutingStrategy.local_first.value, preference=[],
                            allow_simulated_fallback=True)
        db.add(row)
        db.flush()
    return row


def _policy_out(row: RoutingPolicy) -> RoutingPolicyOut:
    return RoutingPolicyOut(strategy=RoutingStrategy(row.strategy), default_model_id=row.default_model_id,
                            preference=[uuid.UUID(m) for m in (row.preference or [])],
                            allow_simulated_fallback=row.allow_simulated_fallback)


def get_policy(db: Session, ctx: AuthContext) -> RoutingPolicyOut:
    return _policy_out(_policy_row(db, ctx.tenant_id))


def update_policy(db: Session, ctx: AuthContext, body: RoutingPolicyUpdate) -> RoutingPolicyOut:
    row = _policy_row(db, ctx.tenant_id)
    fields = body.model_dump(exclude_unset=True)
    ids = set(fields.get("preference") or [])
    if fields.get("default_model_id"):
        ids.add(fields["default_model_id"])
    if ids:
        known = set(db.execute(tenant_filter(select(GatewayModel.id).where(GatewayModel.id.in_(ids)),
                                             GatewayModel, ctx.tenant_id)).scalars())
        unknown = ids - known
        if unknown:
            raise ValidationFailed("Unknown model id(s)", details={"unknown": sorted(str(u) for u in unknown)})
    if "strategy" in fields and fields["strategy"] is not None:
        row.strategy = RoutingStrategy(fields["strategy"]).value
    if "default_model_id" in fields:
        row.default_model_id = fields["default_model_id"]
    if fields.get("preference") is not None:
        seen: list[str] = []
        for m in fields["preference"]:
            if str(m) not in seen:
                seen.append(str(m))
        row.preference = seen
    if fields.get("allow_simulated_fallback") is not None:
        row.allow_simulated_fallback = fields["allow_simulated_fallback"]
    db.flush()
    integrations.audit(db, ctx, "routing.policy.update", resource_type="routing_policy", resource_id=row.id,
                       details={"fields": sorted(fields)})
    return _policy_out(row)


# ---- route planning ----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Candidate:
    model_id: uuid.UUID
    model_name: str
    provider_id: uuid.UUID
    provider_name: str
    provider_kind: ProviderKind
    simulated: bool
    deployment: str
    input_cost_per_1k: float
    output_cost_per_1k: float

    @property
    def external(self) -> bool:
        return self.deployment == "cloud"


@dataclass
class Plan:
    candidates: list[Candidate]
    explicit: bool
    reason: str

    def decision(self, index: int = 0, reason: str | None = None) -> RouteDecision:
        c = self.candidates[index]
        return RouteDecision(
            model_id=c.model_id, provider_id=c.provider_id, provider_kind=c.provider_kind, model_name=c.model_name,
            simulated=c.simulated, reason=reason or self.reason,
            fallbacks=[x.model_id for i, x in enumerate(self.candidates) if i > index])


def required_capabilities(req: ResolveIn) -> set[str]:
    caps = {c.strip().lower() for c in req.capabilities if c.strip()}
    return caps | set(TASK_CAPABILITIES.get(req.task_type, ["chat"]))


def _latency_stats(db: Session, tenant_id: uuid.UUID) -> dict[uuid.UUID, float]:
    since = utcnow() - timedelta(hours=24)
    rows = db.execute(tenant_filter(
        select(UsageRow.model_id, func.avg(UsageRow.latency_ms)).where(
            UsageRow.created_at >= since, UsageRow.ok.is_(True), UsageRow.model_id.is_not(None)
        ).group_by(UsageRow.model_id), UsageRow, tenant_id)).all()
    return {mid: float(avg) for mid, avg in rows}


def plan(db: Session, ctx: AuthContext, req: ResolveIn) -> Plan:
    """Ordered candidate chain for a request, or raise. Pure w.r.t. circuits (does not admit probes)."""
    tid = ctx.tenant_id
    ensure_defaults(db, ctx)
    pmap = _provider_map(db, ctx)
    policy = _policy_row(db, tid)
    need = required_capabilities(req)
    rows = db.execute(tenant_filter(select(GatewayModel), GatewayModel, tid)).scalars().all()

    def cand(r: GatewayModel) -> Candidate | None:
        p = pmap.get(r.provider_id)
        if p is None or not p.enabled:
            return None
        return Candidate(r.id, r.name, r.provider_id, p.name, p.kind, r.simulated or p.simulated, deployment_of(p),
                         r.input_cost_per_1k, r.output_cost_per_1k)

    def fits(r: GatewayModel) -> bool:
        if not need <= set(r.capabilities or []):
            return False
        return not (req.min_context_window and r.context_window and r.context_window < req.min_context_window)

    if req.requested_model_id:
        row = next((r for r in rows if r.id == req.requested_model_id), None)
        if row is None:
            raise NotFound("Requested model not found")
        c = cand(row)
        if not row.enabled or row.status != "active" or c is None:
            raise Conflict("Requested model is disabled or its provider is unavailable")
        if not fits(row):
            raise BadRequest("Requested model lacks required capabilities or context window",
                             details={"required": sorted(need)})
        if circuit.is_open(db, tid, c.provider_id):
            raise Unavailable("Circuit breaker is open for the requested model's provider",
                              details={"provider": c.provider_name})
        return Plan([c], True, "explicitly requested model (no fallback)")

    by_id = {r.id: r for r in rows}
    cands: list[tuple[GatewayModel, Candidate]] = []
    skipped_open = 0
    for r in rows:
        if not r.enabled or r.status != "active" or not fits(r):
            continue
        c = cand(r)
        if c is None:
            continue
        if circuit.is_open(db, tid, c.provider_id):
            skipped_open += 1
            continue
        cands.append((r, c))

    pref = {m: i for i, m in enumerate(policy.preference or [])}
    latency = _latency_stats(db, tid) if policy.strategy == RoutingStrategy.latency.value else {}
    task = req.task_type

    def key(item: tuple[GatewayModel, Candidate]) -> tuple[Any, ...]:
        r, c = item
        cost = c.input_cost_per_1k + c.output_cost_per_1k
        remote = c.deployment != "local"
        rank = pref.get(str(r.id), _UNLISTED)
        task_miss = 0 if task in (r.capabilities or []) else 1
        s = policy.strategy
        if s == RoutingStrategy.cost.value:
            strat: tuple[Any, ...] = (cost, remote, rank)
        elif s == RoutingStrategy.latency.value:
            strat = (r.id not in latency, latency.get(r.id, 0.0), remote, rank)
        elif s == RoutingStrategy.quality.value:
            strat = (rank, remote, cost)
        else:
            strat = (remote, rank, cost)
        return (task_miss, *strat, r.name)

    real = sorted((x for x in cands if not x[1].simulated), key=key)
    sim = sorted((x for x in cands if x[1].simulated), key=key)
    default = policy.default_model_id
    if default is not None and default in by_id:
        real.sort(key=lambda x: x[0].id != default)  # stable: default first, strategy order for the rest
    chain = [c for _, c in real]
    reason = f"strategy={policy.strategy}"
    if default is not None and chain and chain[0].model_id == default:
        reason += "; tenant default model"
    if policy.allow_simulated_fallback:
        chain += [c for _, c in sim]
    if not chain:
        raise Unavailable("No usable model for this request",
                          details={"required_capabilities": sorted(need), "circuits_open": skipped_open,
                                   "simulated_fallback_allowed": policy.allow_simulated_fallback})
    if chain[0].simulated:
        reason = ("no real model available; routed to the deterministic local fallback (simulated, not an LLM). "
                  + reason)
    elif skipped_open:
        reason += f"; {skipped_open} model(s) skipped (circuit open)"
    return Plan(chain, False, f"{reason}; task_type={task}")


def route(db: Session, ctx: AuthContext, req: ResolveIn) -> RouteDecision:
    return plan(db, ctx, req).decision()


# ---- circuits ----------------------------------------------------------------------------------------------
def list_circuits(db: Session, ctx: AuthContext) -> list[CircuitOut]:
    out = []
    for p in sorted(integrations.providers().list_providers(db, ctx), key=lambda x: x.name):
        b = circuit.snapshot(db, ctx.tenant_id, p.id)
        out.append(CircuitOut(provider_id=p.id, provider_name=p.name, state=b.state,
                              consecutive_failures=b.consecutive_failures, opened_at=b.opened_at,
                              next_probe_at=b.next_probe_at, last_error=b.last_error))
    return out


# ---- usage reporting ---------------------------------------------------------------------------------------
def _bucket(key: str, rows: Sequence[Any]) -> UsageBucket:
    lat = sorted(r.latency_ms for r in rows)
    n = len(rows)
    return UsageBucket(
        key=key, requests=n, errors=sum(1 for r in rows if not r.ok),
        prompt_tokens=sum(r.prompt_tokens for r in rows), completion_tokens=sum(r.completion_tokens for r in rows),
        cost_usd=round(sum(r.cost_usd for r in rows), 8), avg_latency_ms=round(sum(lat) / n, 2) if n else 0.0,
        p95_latency_ms=round(lat[max(0, math.ceil(0.95 * n) - 1)], 2) if n else None)


def usage_summary(db: Session, ctx: AuthContext, *, since: datetime | None, until: datetime | None,
                  group_by: str) -> UsageSummary:
    if group_by not in ("model", "provider", "day", "none"):
        raise ValidationFailed("group_by must be one of model|provider|day|none", details={"field": "group_by"})
    until = until or utcnow()
    since = since or until - timedelta(days=7)
    if since >= until:
        raise ValidationFailed("'since' must be before 'until'")
    rows = db.execute(tenant_filter(select(UsageRow).where(UsageRow.created_at >= since,
                                                           UsageRow.created_at < until), UsageRow,
                                    ctx.tenant_id)).scalars().all()
    groups: dict[str, list[Any]] = defaultdict(list)
    if group_by != "none":
        for r in rows:
            k = {"model": r.model_name, "provider": r.provider_name, "day": r.created_at.date().isoformat()}[group_by]
            groups[k].append(r)
    return UsageSummary(since=since, until=until, group_by=group_by,  # type: ignore[arg-type]
                        totals=_bucket("total", rows),
                        buckets=[_bucket(k, v) for k, v in sorted(groups.items())],
                        simulated_requests=sum(1 for r in rows if r.simulated))


def usage_timeseries(db: Session, ctx: AuthContext, days: int) -> list[UsagePoint]:
    today = utcnow().date()
    start = datetime.combine(today - timedelta(days=days - 1), datetime.min.time()).replace(tzinfo=utcnow().tzinfo)
    rows = db.execute(tenant_filter(select(UsageRow).where(UsageRow.created_at >= start), UsageRow,
                                    ctx.tenant_id)).scalars().all()
    agg: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        agg[r.created_at.date().isoformat()].append(r)
    points = []
    for i in range(days):
        d = (today - timedelta(days=days - 1 - i)).isoformat()
        rs = agg.get(d, [])
        points.append(UsagePoint(day=d, requests=len(rs), tokens=sum(r.prompt_tokens + r.completion_tokens
                                                                      for r in rs),
                                 cost_usd=round(sum(r.cost_usd for r in rs), 8)))
    return points


# ---- overview contributors ---------------------------------------------------------------------------------
def overview_models(db: Session, ctx: AuthContext) -> dict[str, Any]:
    ensure_defaults(db, ctx)
    providers = integrations.providers().list_providers(db, ctx)
    usable_real = [p for p in providers if p.enabled and p.kind != ProviderKind.local_fallback
                   and p.status in (ProviderStatus.healthy, ProviderStatus.degraded)]
    enabled = db.execute(tenant_filter(select(func.count()).select_from(GatewayModel).where(
        GatewayModel.enabled.is_(True)), GatewayModel, ctx.tenant_id)).scalar_one()
    open_n = sum(1 for p in providers if circuit.is_open(db, ctx.tenant_id, p.id))
    return {"providers_total": len(providers),
            "providers_healthy": sum(1 for p in providers if p.status == ProviderStatus.healthy),
            "models_enabled": int(enabled), "circuits_open": open_n, "simulated_only": not usable_real}


def overview_usage_24h(db: Session, ctx: AuthContext) -> dict[str, Any]:
    since = utcnow() - timedelta(hours=24)
    rows = db.execute(tenant_filter(select(UsageRow).where(UsageRow.created_at >= since), UsageRow,
                                    ctx.tenant_id)).scalars().all()
    return {"requests": len(rows), "tokens": sum(r.prompt_tokens + r.completion_tokens for r in rows),
            "cost_usd": round(sum(r.cost_usd for r in rows), 8), "errors": sum(1 for r in rows if not r.ok),
            "simulated_requests": sum(1 for r in rows if r.simulated)}

