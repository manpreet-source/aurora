"""Simulation engine: validation, seeded execution through `sim_domain` plugins, run records, compare, export."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import time
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Availability
from ..contracts.protocols import PLUGIN_SIM_DOMAIN, SERVICE_SIMULATION
from ..contracts.sim_core import (
    CompareRunsOut,
    ScenarioOut,
    SimDomainResult,
    SimRunOut,
    SimRunState,
)
from ..errors import NotFound, Unavailable, ValidationFailed
from ..registry import get_plugin, list_plugins
from .models import SimRun, SimScenario

MAX_SEED = 2**32 - 1
MAX_PARAM_BYTES = 64_000
MAX_SERIES_POINTS = 200_000
MAX_TABLE_ROWS = 20_000
EXTERNAL_ENGINES = {"mujoco": Availability.unavailable, "isaac": Availability.unavailable}
_CSV_DANGER = ("=", "+", "-", "@", "\t", "\r")


# ---- domains ------------------------------------------------------------------------------------------------
def domains() -> dict[str, Any]:
    return list_plugins(PLUGIN_SIM_DOMAIN)


def get_domain(name: str) -> Any:
    known = domains()
    if not known:
        raise Unavailable("no simulation domains are installed (sim_domains module absent)", code="unavailable")
    d = get_plugin(PLUGIN_SIM_DOMAIN, name)
    if d is None:
        raise ValidationFailed(f"Unknown simulation domain '{name}'", details={"registered": sorted(known)})
    return d


def validate_params(domain: Any, params: dict[str, Any]) -> dict[str, Any]:
    """Domain validation + engine-level checks (size, unknown keys). Raises ValidationFailed."""
    if len(json.dumps(params, default=str)) > MAX_PARAM_BYTES:
        raise ValidationFailed("parameters too large")
    declared = {p.name for p in domain.describe().parameters}
    unknown = sorted(set(params) - declared) if declared else []
    if unknown:
        raise ValidationFailed(f"Unknown parameter(s) for {domain.name}: {', '.join(unknown)}",
                               details={"unknown": unknown, "declared": sorted(declared)})
    try:
        out = domain.validate_params(dict(params))
    except (ValueError, TypeError, KeyError) as exc:
        raise ValidationFailed(f"Invalid parameters: {exc}") from exc
    return _clean(out)


def check_seed(seed: int) -> int:
    if isinstance(seed, bool) or not 0 <= seed <= MAX_SEED:
        raise ValidationFailed(f"seed must be an integer in 0..{MAX_SEED}")
    return seed


def _clean(v: Any) -> Any:
    """JSON-safe copy: numpy -> python; non-finite floats are rejected (never silently altered)."""
    if hasattr(v, "tolist"):
        v = v.tolist()
    if isinstance(v, bool | str) or v is None:
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError("non-finite number in result")
        return v
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_clean(x) for x in v]
    if hasattr(v, "item"):
        return _clean(v.item())
    raise ValueError(f"unsupported value type {type(v).__name__} in result")


def result_hash(summary: dict[str, Any], series: dict[str, Any], tables: dict[str, Any]) -> str:
    raw = json.dumps({"summary": summary, "series": series, "tables": tables}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def simulate(domain_name: str, params: dict[str, Any], seed: int = 0) -> SimDomainResult:
    """Ephemeral run (no DB). Validates, executes, sanitises. Raises ValidationFailed / Unavailable / ValueError."""
    d = get_domain(domain_name)
    if d.describe().availability == Availability.unavailable:
        raise Unavailable(f"domain {domain_name} is unavailable", code="unavailable")
    check_seed(seed)
    eff = validate_params(d, params)
    res = d.run(eff, seed)
    summary, series, tables = _clean(res.summary), _clean(res.series), _clean(res.tables)
    if sum(len(s) for s in series.values()) > MAX_SERIES_POINTS:
        raise ValueError(f"result exceeds {MAX_SERIES_POINTS} series points")
    if sum(len(t) for t in tables.values()) > MAX_TABLE_ROWS:
        raise ValueError(f"result exceeds {MAX_TABLE_ROWS} table rows")
    return SimDomainResult(summary=summary, series=series, tables=tables)


# ---- scenarios ----------------------------------------------------------------------------------------------
def scenario_out(db: Session, s: SimScenario, run_count: int | None = None) -> ScenarioOut:
    if run_count is None:
        run_count = db.execute(select(func.count()).select_from(SimRun).where(
            SimRun.scenario_id == s.id, SimRun.tenant_id == s.tenant_id)).scalar_one()
    return ScenarioOut(id=s.id, name=s.name, domain=s.domain, parameters=s.parameters, assumptions=s.assumptions,
                       validation_notes=s.validation_notes, description=s.description, version=s.version,
                       run_count=run_count, created_by=s.created_by, created_at=s.created_at, updated_at=s.updated_at)


def get_scenario(db: Session, ctx: AuthContext, scenario_id: uuid.UUID) -> SimScenario:
    s = db.execute(select(SimScenario).where(SimScenario.id == scenario_id,
                                             SimScenario.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if s is None:
        raise NotFound("scenario not found")
    return s


# ---- runs ---------------------------------------------------------------------------------------------------
def run_out(r: SimRun) -> SimRunOut:
    return SimRunOut(id=r.id, scenario_id=r.scenario_id, scenario_version=r.scenario_version, domain=r.domain,
                     state=SimRunState(r.state), seed=r.seed, parameters=r.parameters, summary=r.summary,
                     series_keys=sorted([*r.series, *(f"table:{k}" for k in r.tables)]), mode="simulation",
                     assumptions=r.assumptions, duration_ms=r.duration_ms, task_id=r.task_id, error=r.error,
                     created_by=r.created_by, created_at=r.created_at)


def get_run(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> SimRun:
    r = db.execute(select(SimRun).where(SimRun.id == run_id, SimRun.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("run not found")
    return r


def create_run(db: Session, ctx: AuthContext, scenario_id: uuid.UUID, *, seed: int, overrides: dict[str, Any],
               state: SimRunState) -> SimRun:
    """Validate everything up front (raises 4xx, no row) then store the run record with its copy of the assumptions."""
    s = get_scenario(db, ctx, scenario_id)
    d = get_domain(s.domain)
    if d.describe().availability == Availability.unavailable:
        raise Unavailable(f"domain {s.domain} is unavailable", code="unavailable")
    check_seed(seed)
    eff = validate_params(d, {**s.parameters, **overrides})
    r = SimRun(tenant_id=ctx.tenant_id, scenario_id=s.id, scenario_version=s.version, domain=s.domain,
               state=state.value, seed=seed, parameters=eff, assumptions=s.assumptions,
               validation_notes=s.validation_notes, created_by=ctx.user_id)
    db.add(r)
    db.flush()
    return r


def execute_run(r: SimRun) -> SimRun:
    """Run the domain for a stored run row. Domain failures are recorded (state=failed), not raised."""
    r.state = SimRunState.running.value
    t0 = time.perf_counter()
    try:
        res = simulate(r.domain, r.parameters, r.seed)
        r.summary, r.series, r.tables = res.summary, res.series, res.tables
        r.result_hash = result_hash(res.summary, res.series, res.tables)
        r.state, r.error = SimRunState.succeeded.value, None
    except Exception as exc:  # noqa: BLE001 - recorded on the run, never hidden
        r.state, r.error = SimRunState.failed.value, f"{type(exc).__name__}: {exc}"[:1000]
    finally:
        r.duration_ms = round((time.perf_counter() - t0) * 1000, 3)
    return r


class Engine:
    """Registered as service `simulation_engine`."""

    name = SERVICE_SIMULATION

    def run_scenario(self, db: Session, ctx: AuthContext, scenario_id: uuid.UUID, *, seed: int = 0,
                     overrides: dict[str, Any] | None = None) -> SimRunOut:
        r = create_run(db, ctx, scenario_id, seed=seed, overrides=overrides or {}, state=SimRunState.queued)
        execute_run(r)
        db.flush()
        return run_out(r)

    def simulate(self, domain: str, params: dict[str, Any], seed: int = 0) -> SimDomainResult:
        return simulate(domain, params, seed)


# ---- compare ------------------------------------------------------------------------------------------------
def _num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def compare(runs: list[SimRun], keys: list[str] | None) -> CompareRunsOut:
    ok = [r for r in runs if r.state == SimRunState.succeeded.value]
    notes: list[str] = []
    for r in runs:
        if r.state != SimRunState.succeeded.value:
            notes.append(f"run {r.id} is {r.state}: no values compared")
    if keys is None:
        common = None
        for r in ok:
            ks = {k for k, v in r.summary.items() if _num(v)}
            common = ks if common is None else common & ks
        keys = sorted(common or set())
        if ok and not keys:
            notes.append("runs share no numeric summary keys")
    rows: list[dict[str, Any]] = []
    for k in keys:
        vals = {str(r.id): (r.summary.get(k) if r.state == SimRunState.succeeded.value and _num(r.summary.get(k))
                            else None) for r in runs}
        present = [v for v in vals.values() if v is not None]
        rows.append({"key": k, "values": vals, "spread": (max(present) - min(present)) if present else None})
    same = len({r.scenario_id for r in runs}) == 1
    if not same:
        notes.append("runs come from different scenarios: differences may reflect different models, not parameters")
    if len({r.domain for r in runs}) > 1:
        notes.append("runs use different domains: same-named keys may not mean the same thing")
    if same and len({r.scenario_version for r in runs}) > 1:
        notes.append("scenario was edited between runs (different scenario_version)")
    if len({r.seed for r in runs}) > 1:
        notes.append("seeds differ: stochastic domains will differ even with equal parameters")
    if len({json.dumps(r.parameters, sort_keys=True) for r in runs}) > 1:
        notes.append("effective parameters differ between runs")
    notes.append("simulation results describe a model under its stated assumptions, not reality")
    return CompareRunsOut(run_ids=[r.id for r in runs], rows=rows, same_scenario=same, notes=notes)


# ---- export -------------------------------------------------------------------------------------------------
def _cell(v: Any) -> Any:
    if isinstance(v, str) and v.startswith(_CSV_DANGER):
        return "'" + v  # neutralise spreadsheet formula injection
    if isinstance(v, dict | list):
        return _cell(json.dumps(v, sort_keys=True))
    return v


def series_payload(r: SimRun, keys: list[str] | None = None) -> dict[str, Any]:
    series = {k: v for k, v in r.series.items() if keys is None or k in keys}
    tables = {k: v for k, v in r.tables.items() if keys is None or k in keys or f"table:{k}" in keys}
    return {"run_id": str(r.id), "mode": "simulation", "state": r.state, "seed": r.seed, "result_hash": r.result_hash,
            "series": series, "tables": tables}


def export_json(r: SimRun) -> str:
    rec = {"mode": "simulation", "note": "results of a model under the stated assumptions, not measurements",
           "run": run_out(r).model_dump(mode="json"), "validation_notes": r.validation_notes,
           "result_hash": r.result_hash, "series": r.series, "tables": r.tables}
    return json.dumps(rec, indent=2, sort_keys=True)


def export_csv(r: SimRun, part: str = "auto") -> str:
    if part == "auto":
        part = "series" if r.series else "summary"
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    if part == "summary":
        w.writerow(["key", "value"])
        for k, v in sorted(r.summary.items()):
            w.writerow([_cell(k), _cell(v)])
    elif part == "series":
        names = sorted(r.series)
        w.writerow([_cell(n) for n in names])
        n = max((len(r.series[k]) for k in names), default=0)
        for i in range(n):
            w.writerow([r.series[k][i] if i < len(r.series[k]) else "" for k in names])
    elif part.startswith("table:"):
        rows = r.tables.get(part[6:])
        if rows is None:
            raise NotFound(f"table '{part[6:]}' not found in run")
        cols = sorted({c for row in rows for c in row})
        w.writerow([_cell(c) for c in cols])
        for row in rows:
            w.writerow([_cell(row.get(c, "")) for c in cols])
    else:
        raise ValidationFailed("part must be auto|summary|series|table:<name>")
    return buf.getvalue()
