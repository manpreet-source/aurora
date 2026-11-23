"""eval_bench routes (docs/CONTRACT.md, eval_bench table)."""

from __future__ import annotations

import random
import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..config import Settings
from ..contracts.common import AuthContext, Page
from ..contracts.eval_bench import (
    BaselineCreate,
    BaselineOut,
    CompareRunsIn,
    CompareRunsOut,
    EvalItemOut,
    EvalRunCreate,
    EvalRunOut,
    GateIn,
    GateOut,
    RunState,
    SuiteOut,
    SuiteScore,
)
from ..contracts.tasks import TaskCreate
from ..deps import get_settings, get_tenant_db, require_permissions
from ..errors import AppError, Conflict, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..tasks import service as tasks_service
from . import suites
from .compare import compare, gate
from .models import EvalBenchBaseline, EvalBenchItem, EvalBenchRun
from .scoring import overall, suite_scores, verdict_map

router = APIRouter(tags=["eval_bench"])
_read = require_permissions("eval:read")
_run = require_permissions("eval:run")
_manage = require_permissions("eval:manage")
TERMINAL = {RunState.completed.value, RunState.failed.value, RunState.cancelled.value}


def _out(db: Session, r: EvalBenchRun) -> EvalRunOut:
    scores = suite_scores(db, r)
    return EvalRunOut(id=r.id, label=r.label, state=RunState(r.state), task_id=r.task_id, model_label=r.model_label,
                      simulated=r.simulated, scores=scores, overall=overall(scores), seed=r.seed,
                      created_by=r.created_by, created_at=r.created_at, finished_at=r.finished_at, error=r.error)


def _get_run(db: Session, run_id: uuid.UUID, ctx: AuthContext) -> EvalBenchRun:
    r = db.execute(select(EvalBenchRun).where(EvalBenchRun.id == run_id,
                                              EvalBenchRun.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Evaluation run not found")
    return r


@router.get("/eval/suites", response_model=list[SuiteOut])
def list_suites(ctx: AuthContext = Depends(_read)) -> list[SuiteOut]:
    return [suites.to_out(s) for _, s in sorted(suites.all_suites().items())]


@router.post("/eval/suites/reload", response_model=list[SuiteOut])
def reload_suites(ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db),
                  settings: Settings = Depends(get_settings)) -> list[SuiteOut]:
    suites.configure(settings.datasets_path)
    found = suites.reload()
    audit.record(db, ctx, "eval.suites.reload", resource_type="eval_suites",
                 details={"suites": sorted(found), "skipped_lines": sum(s.skipped_lines for s in found.values())})
    return [suites.to_out(s) for _, s in sorted(found.items())]


@router.post("/eval/runs", response_model=EvalRunOut, status_code=202)
def create_run(body: EvalRunCreate, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> EvalRunOut:
    catalog = suites.all_suites()
    plan: dict[str, dict] = {}
    for key in dict.fromkeys(body.suite_keys):
        s = catalog.get(key)
        if s is None:
            raise ValidationFailed(f"Unknown suite '{key}'", details={"known": sorted(catalog)})
        ok, why = suites.availability(s)
        if not ok:
            raise Unavailable(f"Suite '{key}' is unavailable: {why}", details={"suite": key})
        ids = sorted(i["id"] for i in s.items)
        if body.limit_items is not None and body.limit_items < len(ids):
            ids = sorted(random.Random(f"{body.seed}:{key}").sample(ids, body.limit_items))  # noqa: S311  # nosec B311 - non-cryptographic use (seeded sampling/jitter)
        plan[key] = {"category": s.category.value, "version": s.version, "total": len(ids), "item_ids": ids}
    if "eval.run" not in {k.kind for k in tasks_service.kind_list()}:
        raise Unavailable("Task kind eval.run is not registered (task wiring not loaded)")
    run = EvalBenchRun(tenant_id=ctx.tenant_id, label=body.label, state="queued", model_id=body.model_id,
                       agent_key=body.agent_key, plan=plan, seed=body.seed, created_by=ctx.user_id,
                       params={"timeout": body.timeout_per_item_seconds, "limit_items": body.limit_items})
    db.add(run)
    db.flush()
    audit.record(db, ctx, "eval.run.create", resource_type="eval_run", resource_id=run.id,
                 details={"suites": list(plan), "items": sum(p["total"] for p in plan.values()), "seed": body.seed,
                          "agent_key": body.agent_key, "model_id": str(body.model_id) if body.model_id else None})
    task = tasks_service.submit(db, ctx, TaskCreate(kind="eval.run", title=f"Benchmark {body.label or run.id}"[:200],
                                                    input={"run_id": str(run.id)}),
                                getattr(request.app.state, "workflow_engine", None))
    run = _get_run(db, run.id, ctx)  # the commit inside submit expired the instance
    run.task_id = task.id
    db.flush()
    return _out(db, run)


@router.get("/eval/runs", response_model=Page[EvalRunOut])
def list_runs(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, state: RunState | None = None,
              ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[EvalRunOut]:
    stmt = select(EvalBenchRun).where(EvalBenchRun.tenant_id == ctx.tenant_id)
    if state:
        stmt = stmt.where(EvalBenchRun.state == state.value)
    rows, nxt = paginate(db, stmt, EvalBenchRun, limit=limit, cursor=cursor)
    return Page[EvalRunOut](items=[_out(db, r) for r in rows], next_cursor=nxt)


@router.get("/eval/runs/{run_id}", response_model=EvalRunOut)
def get_run(run_id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> EvalRunOut:
    return _out(db, _get_run(db, run_id, ctx))


@router.get("/eval/runs/{run_id}/items", response_model=Page[EvalItemOut])
def list_items(run_id: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
               suite_key: str | None = None, verdict: str | None = None, ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> Page[EvalItemOut]:
    _get_run(db, run_id, ctx)
    stmt = select(EvalBenchItem).where(EvalBenchItem.run_id == run_id, EvalBenchItem.tenant_id == ctx.tenant_id)
    if suite_key:
        stmt = stmt.where(EvalBenchItem.suite_key == suite_key)
    if verdict:
        stmt = stmt.where(EvalBenchItem.verdict == verdict)
    rows, nxt = paginate(db, stmt, EvalBenchItem, limit=limit, cursor=cursor)
    return Page[EvalItemOut](items=[EvalItemOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.post("/eval/runs/{run_id}/cancel", response_model=EvalRunOut)
def cancel_run(run_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> EvalRunOut:
    r = _get_run(db, run_id, ctx)
    if r.state in TERMINAL:
        raise Conflict(f"Run is already {r.state}", code="run_finished")
    r.state = RunState.cancelled.value
    audit.record(db, ctx, "eval.run.cancel", resource_type="eval_run", resource_id=r.id, details={"task_id": str(r.task_id)})
    task_id = r.task_id
    db.commit()
    if task_id is not None:
        try:
            tasks_service.cancel(db, ctx, task_id, getattr(request.app.state, "workflow_engine", None))
        except AppError:  # task already finished/cancelled: the run state above is authoritative
            db.rollback()
    r = _get_run(db, run_id, ctx)
    if r.finished_at is None:
        from ..clock import utcnow
        r.finished_at = utcnow()
    return _out(db, r)


def _verdicts(db: Session, r: EvalBenchRun) -> dict[str, dict[str, str]]:
    return verdict_map(db, r.id, r.tenant_id)


@router.post("/eval/compare", response_model=CompareRunsOut)
def compare_runs(body: CompareRunsIn, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> CompareRunsOut:
    a, b = _get_run(db, body.run_a, ctx), _get_run(db, body.run_b, ctx)
    return compare(a.id, b.id, suite_scores(db, a), suite_scores(db, b), _verdicts(db, a), _verdicts(db, b),
                   seed_a=a.seed, seed_b=b.seed, sim_a=a.simulated, sim_b=b.simulated)


def _baseline_out(b: EvalBenchBaseline) -> BaselineOut:
    return BaselineOut(id=b.id, label=b.label, run_id=b.run_id, scores=[SuiteScore.model_validate(s) for s in b.scores],
                       simulated=b.simulated, created_by=b.created_by, created_at=b.created_at)


@router.post("/eval/baselines", response_model=BaselineOut, status_code=201)
def create_baseline(body: BaselineCreate, ctx: AuthContext = Depends(_manage),
                    db: Session = Depends(get_tenant_db)) -> BaselineOut:
    r = _get_run(db, body.run_id, ctx)
    if r.state != RunState.completed.value:
        raise Conflict("Only a completed run can be pinned as a baseline", code="run_not_completed")
    scores = suite_scores(db, r)
    if not any(s.executed for s in scores):
        raise Conflict("The run executed no items; it cannot be a baseline", code="nothing_executed")
    b = EvalBenchBaseline(tenant_id=ctx.tenant_id, label=body.label, run_id=r.id,
                          scores=[s.model_dump(mode="json") for s in scores], item_verdicts=_verdicts(db, r),
                          simulated=r.simulated, created_by=ctx.user_id)
    db.add(b)
    db.flush()
    audit.record(db, ctx, "eval.baseline.create", resource_type="eval_baseline", resource_id=b.id,
                 details={"run_id": str(r.id), "label": b.label, "simulated": r.simulated})
    return _baseline_out(b)


@router.get("/eval/baselines", response_model=list[BaselineOut])
def list_baselines(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[BaselineOut]:
    rows = db.execute(select(EvalBenchBaseline).where(EvalBenchBaseline.tenant_id == ctx.tenant_id)
                      .order_by(EvalBenchBaseline.created_at.desc(), EvalBenchBaseline.id.desc()).limit(200)).scalars()
    return [_baseline_out(b) for b in rows]


@router.post("/eval/gate", response_model=GateOut)
def regression_gate(body: GateIn, ctx: AuthContext = Depends(_run), db: Session = Depends(get_tenant_db)) -> GateOut:
    cand = _get_run(db, body.candidate_run_id, ctx)
    base = db.execute(select(EvalBenchBaseline).where(EvalBenchBaseline.id == body.baseline_id,
                                                      EvalBenchBaseline.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if base is None:
        raise NotFound("Baseline not found")
    if cand.state != RunState.completed.value:
        raise Conflict("Candidate run is not completed", code="run_not_completed")
    out = gate([SuiteScore.model_validate(s) for s in base.scores], suite_scores(db, cand), base.item_verdicts,
               _verdicts(db, cand), max_regression=body.max_regression,
               require_same_versions=body.require_same_versions, sim_base=base.simulated, sim_cand=cand.simulated)
    audit.record(db, ctx, "eval.gate", resource_type="eval_run", resource_id=cand.id,
                 details={"baseline_id": str(base.id), "verdict": out.verdict, "max_regression": body.max_regression})
    return out
