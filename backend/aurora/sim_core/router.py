"""sim_core routes (docs/CONTRACT.md, sim_core table). Every result is a MODEL result (mode="simulation")."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..contracts.common import AuthContext, Page
from ..contracts.sim_core import (
    CompareRunsIn,
    CompareRunsOut,
    ScenarioCreate,
    ScenarioOut,
    ScenarioUpdate,
    SimEngineStatusOut,
    SimRunCreate,
    SimRunOut,
    SimRunState,
    ValidateScenarioOut,
)
from ..contracts.tasks import TaskCreate
from ..deps import get_tenant_db, require_permissions
from ..errors import Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from . import engine
from .models import SimRun, SimScenario

router = APIRouter(tags=["sim_core"])
_read = require_permissions("sim:read")
_run = require_permissions("sim:run")
_manage = require_permissions("sim:manage")


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/simulation/status", response_model=SimEngineStatusOut)
def status(ctx: AuthContext = Depends(_read)) -> SimEngineStatusOut:
    return SimEngineStatusOut(mode="simulation", domains=len(engine.domains()),
                              external_engines=engine.EXTERNAL_ENGINES)


# ---- scenarios ----------------------------------------------------------------------------------------------
@router.post("/simulation/scenarios", status_code=201, response_model=ScenarioOut)
def create_scenario(body: ScenarioCreate, ctx: AuthContext = Depends(_run),
                    db: Session = Depends(get_tenant_db)) -> ScenarioOut:
    params = engine.validate_params(engine.get_domain(body.domain), body.parameters)
    s = SimScenario(tenant_id=ctx.tenant_id, name=body.name.strip(), domain=body.domain, parameters=params,
                    assumptions=body.assumptions.strip(), validation_notes=body.validation_notes.strip(),
                    description=body.description, version=1, created_by=ctx.user_id)
    if len(s.assumptions) < 20 or len(s.validation_notes) < 20:
        raise ValidationFailed("assumptions and validation_notes must be substantive (>= 20 characters)")
    db.add(s)
    db.flush()
    audit.record(db, ctx, "sim.scenario.create", resource_type="sim_scenario", resource_id=s.id,
                 details={"domain": s.domain, "name": s.name})
    return engine.scenario_out(db, s, 0)


@router.get("/simulation/scenarios", response_model=Page[ScenarioOut])
def list_scenarios(limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                   domain: str | None = Query(None, max_length=60), q: str | None = Query(None, max_length=200),
                   ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ScenarioOut]:
    stmt = select(SimScenario).where(SimScenario.tenant_id == ctx.tenant_id)
    if domain:
        stmt = stmt.where(SimScenario.domain == domain)
    if q:
        stmt = stmt.where(SimScenario.name.ilike(_like(q), escape="\\"))
    rows, nxt = paginate(db, stmt, SimScenario, limit=limit, cursor=cursor)
    counts = dict(db.execute(select(SimRun.scenario_id, func.count()).where(
        SimRun.tenant_id == ctx.tenant_id, SimRun.scenario_id.in_([s.id for s in rows])
    ).group_by(SimRun.scenario_id)).all()) if rows else {}
    return Page[ScenarioOut](items=[engine.scenario_out(db, s, counts.get(s.id, 0)) for s in rows], next_cursor=nxt)


@router.post("/simulation/scenarios/validate", response_model=ValidateScenarioOut)
def validate_scenario(body: ScenarioCreate, ctx: AuthContext = Depends(_read)) -> ValidateScenarioOut:
    errors: list[str] = []
    norm: dict[str, Any] | None = None
    try:
        norm = engine.validate_params(engine.get_domain(body.domain), body.parameters)
    except (ValidationFailed, Unavailable) as exc:
        errors.append(exc.message if hasattr(exc, "message") else str(exc))
    if len(body.assumptions.strip()) < 20:
        errors.append("assumptions must be substantive (>= 20 characters)")
    if len(body.validation_notes.strip()) < 20:
        errors.append("validation_notes must be substantive (>= 20 characters)")
    return ValidateScenarioOut(valid=not errors, errors=errors, normalised_parameters=norm if not errors else None)


@router.get("/simulation/scenarios/{scenario_id}", response_model=ScenarioOut)
def get_scenario(scenario_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> ScenarioOut:
    return engine.scenario_out(db, engine.get_scenario(db, ctx, scenario_id))


@router.patch("/simulation/scenarios/{scenario_id}", response_model=ScenarioOut)
def update_scenario(scenario_id: uuid.UUID, body: ScenarioUpdate, ctx: AuthContext = Depends(_run),
                    db: Session = Depends(get_tenant_db)) -> ScenarioOut:
    s = engine.get_scenario(db, ctx, scenario_id)
    changed: list[str] = []
    if body.name is not None and body.name.strip() != s.name:
        if not body.name.strip():
            raise ValidationFailed("name must not be empty")
        s.name = body.name.strip()
        changed.append("name")
    if body.parameters is not None:
        params = engine.validate_params(engine.get_domain(s.domain), body.parameters)
        if params != s.parameters:
            s.parameters = params
            changed.append("parameters")
    for f in ("assumptions", "validation_notes"):
        v = getattr(body, f)
        if v is not None and v.strip() != getattr(s, f):
            if len(v.strip()) < 20:
                raise ValidationFailed(f"{f} must be substantive (>= 20 characters)")
            setattr(s, f, v.strip())
            changed.append(f)
    if body.description is not None and body.description != s.description:
        s.description = body.description[:2000]
        changed.append("description")
    if changed:
        s.version += 1
        audit.record(db, ctx, "sim.scenario.update", resource_type="sim_scenario", resource_id=s.id,
                     details={"fields": changed, "version": s.version})
    db.flush()
    return engine.scenario_out(db, s)


@router.delete("/simulation/scenarios/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: uuid.UUID, ctx: AuthContext = Depends(_manage),
                    db: Session = Depends(get_tenant_db)) -> Response:
    s = engine.get_scenario(db, ctx, scenario_id)
    audit.record(db, ctx, "sim.scenario.delete", resource_type="sim_scenario", resource_id=s.id,
                 details={"name": s.name, "domain": s.domain})
    db.delete(s)
    return Response(status_code=204)


# ---- runs ---------------------------------------------------------------------------------------------------
def _submit_task(request: Request, db: Session, ctx: AuthContext, run: SimRun) -> None:
    from ..tasks import service as tasks_service  # lazy: tasks is the durable-work provider

    if not ctx.can("tasks:create"):
        raise Forbidden("Missing permission", details={"required": ["tasks:create"]}, code="permission_denied")
    t = tasks_service.submit(db, ctx, TaskCreate(kind="simulation.run", title=f"Simulation {run.domain} seed={run.seed}",
                                                 input={"run_id": str(run.id)}),
                             getattr(request.app.state, "workflow_engine", None))
    run.task_id = t.id


@router.post("/simulation/scenarios/{scenario_id}/runs", status_code=201, response_model=SimRunOut)
def run_scenario(scenario_id: uuid.UUID, body: SimRunCreate, request: Request, ctx: AuthContext = Depends(_run),
                 db: Session = Depends(get_tenant_db)) -> SimRunOut:
    if body.async_task:
        try:
            from ..tasks import kinds as task_kinds

            registered = task_kinds.get_kind("simulation.run") is not None
        except ImportError:
            registered = False
        if not registered:
            raise Unavailable("task kind 'simulation.run' is not registered: async simulation unavailable; "
                              "run synchronously (async_task=false)", code="unavailable")
    r = engine.create_run(db, ctx, scenario_id, seed=body.seed, overrides=body.overrides,
                          state=SimRunState.queued if body.async_task else SimRunState.running)
    audit.record(db, ctx, "sim.run.create", resource_type="sim_run", resource_id=r.id,
                 details={"scenario_id": str(scenario_id), "domain": r.domain, "seed": r.seed,
                          "async": body.async_task, "overrides": sorted(body.overrides)})
    if body.async_task:
        _submit_task(request, db, ctx, r)  # commits the session (run row included) before waking the worker
    else:
        engine.execute_run(r)
        audit.record(db, ctx, "sim.run.finish", resource_type="sim_run", resource_id=r.id,
                     outcome="success" if r.state == "succeeded" else "failure",
                     details={"state": r.state, "result_hash": r.result_hash, "error": (r.error or "")[:200]})
    db.flush()
    return engine.run_out(r)


@router.get("/simulation/runs", response_model=Page[SimRunOut])
def list_runs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, scenario_id: uuid.UUID | None = None,
              domain: str | None = Query(None, max_length=60), state: SimRunState | None = None,
              ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[SimRunOut]:
    stmt = select(SimRun).where(SimRun.tenant_id == ctx.tenant_id)
    if scenario_id:
        stmt = stmt.where(SimRun.scenario_id == scenario_id)
    if domain:
        stmt = stmt.where(SimRun.domain == domain)
    if state:
        stmt = stmt.where(SimRun.state == state.value)
    rows, nxt = paginate(db, stmt, SimRun, limit=limit, cursor=cursor)
    return Page[SimRunOut](items=[engine.run_out(r) for r in rows], next_cursor=nxt)


@router.post("/simulation/runs/compare", response_model=CompareRunsOut)
def compare_runs(body: CompareRunsIn, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> CompareRunsOut:
    ids = list(dict.fromkeys(body.run_ids))
    if len(ids) < 2:
        raise ValidationFailed("compare needs at least 2 distinct runs")
    found = {r.id: r for r in db.execute(select(SimRun).where(SimRun.id.in_(ids),
                                                              SimRun.tenant_id == ctx.tenant_id)).scalars()}
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise NotFound("run not found", details={"missing": missing})
    return engine.compare([found[i] for i in ids], body.keys)


@router.get("/simulation/runs/{run_id}", response_model=SimRunOut)
def get_run(run_id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> SimRunOut:
    return engine.run_out(engine.get_run(db, ctx, run_id))


@router.get("/simulation/runs/{run_id}/series")
def run_series(run_id: uuid.UUID, key: list[str] | None = Query(None), ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> dict[str, Any]:
    return engine.series_payload(engine.get_run(db, ctx, run_id), key)


@router.get("/simulation/runs/{run_id}/export")
def export_run(run_id: uuid.UUID, format: str = Query("json", pattern="^(csv|json)$"),
               part: str = Query("auto", max_length=80), ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> Response:
    r = engine.get_run(db, ctx, run_id)
    if format == "csv":
        body, media = engine.export_csv(r, part), "text/csv"
    else:
        body, media = engine.export_json(r), "application/json"
    return Response(content=body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="sim-run-{r.id}.{format}"', "X-Aurora-Mode": "simulation"})
