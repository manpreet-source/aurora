"""System service: overview aggregation, module registry, tenant settings, analytics. All DB access lives here."""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import platform
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import FastAPI
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aurora import __version__, registry
from aurora.clock import utcnow
from aurora.contracts import system as c
from aurora.contracts.common import AuthContext, Maturity
from aurora.errors import Unavailable, ValidationFailed
from aurora.modules import CAPABILITY_MODULES, MODULES, PLANNED

from .models import SystemSettings
from .schemas import AnalyticsResult

log = logging.getLogger("aurora.system")

CONTRIBUTOR_BUDGET_SECONDS = 1.0
_SECTION_MODELS: dict[str, type[BaseModel]] = {
    "tasks": c.TasksSection, "conversations": c.ConversationsSection, "memory": c.MemorySection,
    "models": c.ModelsSection, "security": c.SecuritySection, "compute": c.ComputeSection,
    "budgets": c.BudgetsSection, "usage_24h": c.UsageSection, "audit": c.AuditSection,
    "integrations": c.IntegrationsSection,
}
# Phase 2-9: optional sections. No contributor => silently absent (module not loaded); a failing contributor is reported.
_OPTIONAL_SECTION_MODELS: dict[str, type[BaseModel]] = {
    "agents": c.AgentsSection, "research": c.ResearchSection, "knowledge_graph": c.KnowledgeGraphSection,
    "documents": c.DocumentsSection, "learning": c.LearningSection, "evaluation": c.EvaluationSection,
    "evolution": c.EvolutionSection, "training": c.TrainingSection, "experiments": c.ExperimentsSection,
    "simulation": c.SimulationSection, "sandbox": c.SandboxSection, "innovation": c.InnovationSection,
    "quantum": c.QuantumSection, "cognitive": c.CognitiveSection, "robotics": c.RoboticsSection,
    "notifications": c.NotificationsSection, "backups": c.BackupsSection, "storage": c.StorageSection,
}


# Loaded modules whose capability is narrower than "implemented" (see docs/KNOWN_LIMITATIONS.md).
_PARTIAL_MATURITY: dict[str, Maturity] = {
    "gateway_providers": Maturity.partial,  # real OpenAI-compatible/Anthropic adapters + a simulated fallback
    "memory": Maturity.partial,  # basic retrieval; hashed non-neural embeddings
    "compute": Maturity.partial,  # local/CPU only; no cloud executor
}


# ---- version / modules -------------------------------------------------------------------------------------
def version_info(app: FastAPI) -> c.VersionOut:
    return c.VersionOut(version=__version__, environment=app.state.settings.env, python=platform.python_version(),
                        commit=os.environ.get("AURORA_COMMIT") or None)


_MATURITY_RANK = {"planned": 0, "research": 1, "simulated": 2, "partial": 3, "implemented": 4}


def _maturity(name: str, ceiling: str) -> Maturity:
    """Spec ceiling (or the Phase 1 partial table), lowered -- never raised -- by a module's own `MATURITY` export."""
    base = str(_PARTIAL_MATURITY.get(name, ceiling))
    declared = getattr(sys.modules.get(f"aurora.{name}"), "MATURITY", None)
    if isinstance(declared, str) and declared in _MATURITY_RANK and _MATURITY_RANK[declared] < _MATURITY_RANK[base]:
        base = declared
    return Maturity(base)


def module_statuses(app: FastAPI) -> list[c.ModuleStatusOut]:
    state = {m.name: m for m in getattr(app.state, "module_status", [])}
    module_names = {spec.name for spec in MODULES}
    kind_by_name = {name: kind for name, _label, kind in PLANNED}
    out: list[c.ModuleStatusOut] = []
    status: Literal["active", "degraded", "planned", "research", "error", "skipped"]
    for spec in MODULES:
        m = state.get(spec.name)
        if m is None or m.status == "skipped":
            status, detail = "skipped", (m.detail if m else "") or "not loaded"
            if spec.name in kind_by_name:  # nav capability with the same name: keep the honest planned/research label
                status = "research" if kind_by_name[spec.name] == "research" else "planned"
                detail = "Not loaded in this process."
        elif m.status == "loaded":
            status, detail = "active", ""
        else:
            status, detail = "error", m.detail
        # maturity is only claimed for what is actually loaded
        maturity = _maturity(spec.name, spec.maturity) if status == "active" else Maturity.planned
        out.append(c.ModuleStatusOut(name=spec.name, label=spec.label, phase=spec.phase, maturity=maturity,
                                     status=status, detail=detail or spec.description))
    for name, label, kind in PLANNED:
        if name in module_names:
            continue  # represented by its module row above
        backing = [b for b in CAPABILITY_MODULES.get(name, ()) if state.get(b) and state[b].status == "loaded"]
        if backing:
            out.append(c.ModuleStatusOut(name=name, label=label, phase=2, maturity=Maturity.partial, status="active",
                                         detail="Backed by loaded modules: " + ", ".join(backing)))
            continue
        out.append(c.ModuleStatusOut(
            name=name, label=label, phase=2, maturity=Maturity(kind),
            status="research" if kind == "research" else "planned",
            detail="Not implemented in this build." + (" Research only." if kind == "research" else "")))
    return out


# ---- overview ----------------------------------------------------------------------------------------------
def _run_contributors(db: Session, ctx: AuthContext) -> tuple[dict[str, BaseModel], list[str]]:
    contributors = registry.overview_contributors()
    sections: dict[str, BaseModel] = {}
    unavailable: list[str] = []
    for name, model in {**_SECTION_MODELS, **_OPTIONAL_SECTION_MODELS}.items():
        fn = contributors.get(name)
        if fn is None:
            if name in _SECTION_MODELS:
                unavailable.append(name)
            continue
        started = time.monotonic()
        try:
            with db.begin_nested():
                raw = fn(db, ctx)
            parsed = model.model_validate(raw)
        except (ValidationError, Exception) as exc:  # noqa: BLE001 - one failing module must not blank the page
            log.warning("overview contributor %r failed: %s: %s", name, type(exc).__name__, exc)
            unavailable.append(name)
            continue
        if time.monotonic() - started > CONTRIBUTOR_BUDGET_SECONDS:
            log.warning("overview contributor %r exceeded %.1fs budget", name, CONTRIBUTOR_BUDGET_SECONDS)
            unavailable.append(name)
            continue
        sections[name] = parsed
    return sections, unavailable


def _alerts(s: dict[str, BaseModel]) -> tuple[list[c.OverviewAlert], list[str]]:
    alerts: list[c.OverviewAlert] = []
    notes: list[str] = []
    sec = s.get("security")
    if isinstance(sec, c.SecuritySection):
        if sec.stop_active:
            alerts.append(c.OverviewAlert(severity="critical", href="/security",
                                          message="STOP is active: generation and task starts are halted."))
        if sec.pending_approvals:
            alerts.append(c.OverviewAlert(severity="warning", href="/security",
                                          message=f"{sec.pending_approvals} approval request(s) pending."))
    mod = s.get("models")
    if isinstance(mod, c.ModelsSection):
        if mod.circuits_open:
            alerts.append(c.OverviewAlert(severity="warning", href="/models",
                                          message=f"{mod.circuits_open} provider circuit(s) open."))
        if mod.simulated_only:
            notes.append("Only the deterministic local fallback is configured: replies are simulated, "
                         "not produced by a real model.")
    bud = s.get("budgets")
    if isinstance(bud, c.BudgetsSection) and bud.budgets_at_risk:
        alerts.append(c.OverviewAlert(severity="warning", href="/settings",
                                      message=f"{bud.budgets_at_risk} budget(s) at 80% or more of a hard limit."))
    aud = s.get("audit")
    if isinstance(aud, c.AuditSection) and aud.chain_valid is False:
        alerts.append(c.OverviewAlert(severity="critical", href="/security",
                                      message="Audit hash chain verification failed."))
    use = s.get("usage_24h")
    if isinstance(use, c.UsageSection) and use.simulated_requests:
        notes.append(f"{use.simulated_requests} request(s) in the last 24 h were served by the simulated fallback.")
    return alerts, notes


def overview_state(app: FastAPI, db: Session, ctx: AuthContext) -> c.OverviewState:
    sections, unavailable = _run_contributors(db, ctx)
    alerts, notes = _alerts(sections)
    modules = module_statuses(app)
    errored = [m.name for m in modules if m.status == "error"]
    for name in errored:
        alerts.append(c.OverviewAlert(severity="critical", href=None, message=f"Module '{name}' failed to load."))
    if unavailable:
        notes.append("Unavailable sections (module not loaded or failed): " + ", ".join(unavailable) + ".")
    started = getattr(app.state, "started_monotonic", time.monotonic())
    sysinfo = c.SystemInfo(
        status="degraded" if (errored or unavailable) else "ok", version=__version__,
        environment=app.state.settings.env, uptime_seconds=round(max(0.0, time.monotonic() - started), 1),
        database=app.state.engine.dialect.name, python=platform.python_version())
    return c.OverviewState(generated_at=utcnow(), system=sysinfo, modules=modules, alerts=alerts,
                           unavailable=unavailable, honesty_notes=notes, **sections)  # type: ignore[arg-type]


# ---- settings ----------------------------------------------------------------------------------------------
_FIELDS = tuple(c.SettingsUpdate.model_fields)
_NON_NULLABLE = {"chat_temperature", "chat_max_tokens", "require_approval_for_high_risk", "allow_cloud_compute"}


def _row(db: Session, ctx: AuthContext) -> SystemSettings | None:
    return db.execute(select(SystemSettings).where(SystemSettings.tenant_id == ctx.tenant_id)).scalar_one_or_none()


def get_settings(db: Session, ctx: AuthContext) -> c.TenantSettings:
    """Stored settings, or documented defaults when the tenant never changed anything (no write on read)."""
    row = _row(db, ctx)
    if row is None:
        return c.TenantSettings()
    return c.TenantSettings(**{f: getattr(row, f) for f in c.TenantSettings.model_fields if hasattr(row, f)})


def update_settings(db: Session, ctx: AuthContext, body: c.SettingsUpdate) -> c.TenantSettings:
    from aurora.audit import service as audit
    from aurora.gateway_routing import service as routing
    from aurora.security import service as security

    changes = {f: getattr(body, f) for f in body.model_fields_set if f in _FIELDS}
    bad = sorted(f for f in changes if changes[f] is None and f in _NON_NULLABLE)
    if bad:
        raise ValidationFailed("These settings cannot be null", details={"fields": bad})
    if changes.get("default_model_id") is not None:
        known = {m.id for m in routing.list_models(db, ctx)}
        if changes["default_model_id"] not in known:
            raise ValidationFailed("default_model_id is not a known model", details={"field": "default_model_id"})
    security.require_allowed(db, ctx, "settings.update", resource="tenant_settings")  # may commit before raising

    row = _row(db, ctx)
    if row is None:
        try:
            with db.begin_nested():
                row = SystemSettings(tenant_id=ctx.tenant_id)
                db.add(row)
        except IntegrityError:  # concurrent first write
            row = _row(db, ctx)
    if row is None:  # pragma: no cover - unreachable unless the row vanished mid-request
        raise Unavailable("Settings could not be saved; retry")
    before = get_settings(db, ctx).model_dump(mode="json")
    for f, v in changes.items():
        setattr(row, f, v)
    db.flush()
    after = get_settings(db, ctx)
    diff = {f: {"from": before.get(f), "to": after.model_dump(mode="json").get(f)} for f in changes
            if before.get(f) != after.model_dump(mode="json").get(f)}
    audit.record(db, ctx, "settings.update", resource_type="settings", resource_id=str(row.id),
                 details={"changed": diff})
    return after


# ---- analytics ---------------------------------------------------------------------------------------------
MAX_RANGE_DAYS = 366
MAX_TASK_ROWS = 10_000
USAGE_GROUPS = ("day", "model", "provider", "none")
TASK_GROUPS = ("day", "status", "kind", "none")
USAGE_COLUMNS = ["key", "requests", "errors", "prompt_tokens", "completion_tokens", "total_tokens", "cost_usd",
                 "avg_latency_ms", "p95_latency_ms"]
TASK_COLUMNS = ["key", "tasks", "succeeded", "failed", "cancelled", "avg_duration_seconds"]


def _aware(d: datetime) -> datetime:
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def resolve_range(since: datetime | None, until: datetime | None) -> tuple[datetime, datetime]:
    until_d = _aware(until) if until else utcnow()
    since_d = _aware(since) if since else until_d - timedelta(days=7)
    if since_d >= until_d:
        raise ValidationFailed("'since' must be before 'until'", details={"field": "since"})
    if until_d - since_d > timedelta(days=MAX_RANGE_DAYS):
        raise ValidationFailed(f"Date range is limited to {MAX_RANGE_DAYS} days", details={"field": "since"})
    return since_d, until_d


def _usage(db: Session, ctx: AuthContext, since: datetime, until: datetime, group_by: str) -> AnalyticsResult:
    from aurora.gateway_routing import service as routing

    if not ctx.can("budgets:read"):
        from aurora.errors import Forbidden
        raise Forbidden("Missing permission", details={"required": ["budgets:read"]}, code="permission_denied")
    summ = routing.usage_summary(db, ctx, since=since, until=until, group_by=group_by)

    def row(b: Any) -> dict[str, Any]:
        return {"key": b.key, "requests": b.requests, "errors": b.errors, "prompt_tokens": b.prompt_tokens,
                "completion_tokens": b.completion_tokens, "total_tokens": b.prompt_tokens + b.completion_tokens,
                "cost_usd": b.cost_usd, "avg_latency_ms": b.avg_latency_ms, "p95_latency_ms": b.p95_latency_ms}

    totals = row(summ.totals)
    totals["simulated_requests"] = summ.simulated_requests
    notes = []
    if summ.simulated_requests:
        notes.append(f"{summ.simulated_requests} request(s) were served by the simulated fallback.")
    return AnalyticsResult(dataset="usage", group_by=group_by, since=since, until=until, columns=USAGE_COLUMNS,
                           rows=[row(b) for b in summ.buckets], totals=totals, notes=notes)


def _tasks(db: Session, ctx: AuthContext, since: datetime, until: datetime, group_by: str) -> AnalyticsResult:
    from aurora.tasks import service as tasks

    picked: list[Any] = []
    cursor: str | None = None
    truncated = False
    done = False
    while not done:
        page, cursor = tasks.list_tasks(db, ctx, limit=200, cursor=cursor, status=None, kind=None, q=None)
        for t in page:  # newest first
            created = _aware(t.created_at)
            if created < since:
                done = True
                break
            if created < until:
                picked.append(t)
        if cursor is None:
            done = True
        elif len(picked) >= MAX_TASK_ROWS:
            truncated, done = True, True
    groups: dict[str, list[Any]] = defaultdict(list)
    for t in picked:
        key = {"day": _aware(t.created_at).date().isoformat(), "status": str(getattr(t.status, "value", t.status)),
               "kind": t.kind, "none": "total"}[group_by]
        groups[key].append(t)

    def row(key: str, ts: list[Any]) -> dict[str, Any]:
        st = [str(getattr(t.status, "value", t.status)) for t in ts]
        durs = [(_aware(t.finished_at) - _aware(t.started_at)).total_seconds() for t, s in zip(ts, st, strict=True)
                if t.started_at and t.finished_at and s == "succeeded"]
        return {"key": key, "tasks": len(ts), "succeeded": st.count("succeeded"), "failed": st.count("failed"),
                "cancelled": st.count("cancelled"),
                "avg_duration_seconds": round(sum(durs) / len(durs), 3) if durs else None}

    rows = [row(k, v) for k, v in sorted(groups.items())] if group_by != "none" else []
    notes = ["Tasks are limited to those the caller may see."]
    if truncated:
        notes.append(f"Result truncated at {MAX_TASK_ROWS} tasks; narrow the date range.")
    return AnalyticsResult(dataset="tasks", group_by=group_by, since=since, until=until, columns=TASK_COLUMNS,
                           rows=rows, totals=row("total", picked), notes=notes)


def analytics_query(db: Session, ctx: AuthContext, *, dataset: str, since: datetime | None,
                    until: datetime | None, group_by: str) -> AnalyticsResult:
    allowed = {"usage": USAGE_GROUPS, "tasks": TASK_GROUPS}
    if dataset not in allowed:
        raise ValidationFailed("dataset must be usage|tasks", details={"field": "dataset"})
    if group_by not in allowed[dataset]:
        raise ValidationFailed(f"group_by for '{dataset}' must be one of {'|'.join(allowed[dataset])}",
                               details={"field": "group_by"})
    s, u = resolve_range(since, until)
    return (_usage if dataset == "usage" else _tasks)(db, ctx, s, u, group_by)


def _csv_cell(v: Any) -> str:
    text = "" if v is None else str(v)
    # neutralise spreadsheet formula injection (model/provider names are not fully trusted)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not _is_number(v) else text


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def to_csv(result: AnalyticsResult) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(result.columns)
    for r in result.rows:
        w.writerow([_csv_cell(r.get(col)) for col in result.columns])
    return buf.getvalue()


def to_json(result: AnalyticsResult) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2)


def export_analytics(db: Session, ctx: AuthContext, *, dataset: str, since: datetime | None, until: datetime | None,
                     group_by: str, fmt: str) -> tuple[str, str, str]:
    """(body, media_type, filename). Audited; contains aggregates only (no message bodies, no secrets)."""
    from aurora.audit import service as audit

    if fmt not in ("csv", "json"):
        raise ValidationFailed("format must be csv|json", details={"field": "format"})
    res = analytics_query(db, ctx, dataset=dataset, since=since, until=until, group_by=group_by)
    audit.record(db, ctx, "analytics.export", resource_type="analytics", resource_id=dataset,
                 details={"format": fmt, "group_by": group_by, "since": res.since.isoformat(),
                          "until": res.until.isoformat(), "rows": len(res.rows)})
    body = to_csv(res) if fmt == "csv" else to_json(res)
    media = "text/csv; charset=utf-8" if fmt == "csv" else "application/json"
    return body, media, f"aurora-{dataset}-{group_by}-{res.since.date()}_{res.until.date()}.{fmt}"
