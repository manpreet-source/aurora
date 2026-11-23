"""experiments business logic. Tenant-scoped; mutations audited in the caller's transaction."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.experiments import (
    CompleteIn,
    DatasetCreate,
    DatasetOut,
    DatasetVersionCreate,
    DatasetVersionOut,
    ExperimentCreate,
    ExperimentOut,
    ExperimentStatus,
    ExperimentUpdate,
    ProgressOut,
    ReproduceOut,
    ReproductionCheckOut,
    RunCreate,
    RunOut,
    RunState,
)
from ..contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR
from ..contracts.tasks import TaskCreate
from ..errors import Conflict, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from ..tasks import service as tasks_service
from .executors import TOLERANCE, compare_results, executor_unavailable_reason, repro_info
from .models import ExpDataset, ExpDatasetVersion, Experiment, ExperimentRun

TASK_KIND = "experiments.run"
MAX_JSON_BYTES = 64_000


def _size(obj: Any, what: str) -> None:
    import json
    if len(json.dumps(obj, default=str)) > MAX_JSON_BYTES:
        raise ValidationFailed(f"{what} is too large (max {MAX_JSON_BYTES} bytes serialised)")


# ---- loaders ----------------------------------------------------------------------------------------------------------
def _exp(db: Session, ctx: AuthContext, eid: uuid.UUID) -> Experiment:
    e = db.execute(select(Experiment).where(Experiment.id == eid, Experiment.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if e is None:
        raise NotFound("Experiment not found")
    return e


def _run(db: Session, ctx: AuthContext, rid: uuid.UUID) -> ExperimentRun:
    r = db.execute(select(ExperimentRun).where(ExperimentRun.id == rid,
                                               ExperimentRun.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Run not found")
    return r


def _dataset(db: Session, ctx: AuthContext, did: uuid.UUID) -> ExpDataset:
    d = db.execute(select(ExpDataset).where(ExpDataset.id == did, ExpDataset.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if d is None:
        raise NotFound("Dataset not found")
    return d


def _version_exists(db: Session, ctx: AuthContext, vid: uuid.UUID) -> None:
    ok = db.execute(select(ExpDatasetVersion.id).where(ExpDatasetVersion.id == vid,
                                                       ExpDatasetVersion.tenant_id == ctx.tenant_id)).first()
    if ok is None:
        raise ValidationFailed("dataset_version_id does not exist in this tenant")


# ---- outputs ----------------------------------------------------------------------------------------------------------
def _extras(db: Session, ctx: AuthContext, ids: list[uuid.UUID]) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, bool]]:
    if not ids:
        return {}, {}
    counts = dict(db.execute(select(ExperimentRun.experiment_id, func.count()).where(
        ExperimentRun.tenant_id == ctx.tenant_id, ExperimentRun.experiment_id.in_(ids))
        .group_by(ExperimentRun.experiment_id)).all())
    repro: dict[uuid.UUID, bool] = {}
    rows = db.execute(select(ExperimentRun.experiment_id, ExperimentRun.reproducible).where(
        ExperimentRun.tenant_id == ctx.tenant_id, ExperimentRun.experiment_id.in_(ids),
        ExperimentRun.reproducible.is_not(None)).order_by(ExperimentRun.finished_at.asc())).all()
    for eid, val in rows:  # latest recorded reproduction comparison wins
        repro[eid] = bool(val)
    return counts, repro


def exp_outs(db: Session, ctx: AuthContext, rows: list[Experiment]) -> list[ExperimentOut]:
    counts, repro = _extras(db, ctx, [r.id for r in rows])
    return [ExperimentOut(
        id=e.id, title=e.title, question=e.question, hypothesis=e.hypothesis, references=list(e.references or []),
        baseline=e.baseline, config=e.config or {}, dataset_version_id=e.dataset_version_id, metrics=list(e.metrics or []),
        executor=e.executor, project_id=e.project_id, status=ExperimentStatus(e.status), limitations=e.limitations or "",
        conclusion=e.conclusion, run_count=counts.get(e.id, 0), reproducible=repro.get(e.id), created_by=e.created_by,
        created_at=e.created_at, completed_at=e.completed_at) for e in rows]


def run_out(r: ExperimentRun) -> RunOut:
    return RunOut(id=r.id, experiment_id=r.experiment_id, state=RunState(r.state), seed=r.seed, config=r.config or {},
                  results=r.results or {}, repro=r.repro,  # type: ignore[arg-type]  # pydantic coerces the stored dict to ReproInfo
                  task_id=r.task_id, simulated=bool(r.simulated), error=r.error,
                  reproduction_of=r.reproduction_of, created_at=r.created_at, finished_at=r.finished_at)


def _ds_out(d: ExpDataset) -> DatasetOut:
    return DatasetOut(id=d.id, name=d.name, description=d.description, license=d.license, source=d.source,
                      latest_version=d.latest_version, created_by=d.created_by, created_at=d.created_at)


def _ver_out(v: ExpDatasetVersion) -> DatasetVersionOut:
    return DatasetVersionOut(id=v.id, dataset_id=v.dataset_id, version=v.version, content_ref=v.content_ref, sha256=v.sha256,
                             row_count=v.row_count, notes=v.notes, created_at=v.created_at)


# ---- experiments ------------------------------------------------------------------------------------------------------
def create(db: Session, ctx: AuthContext, body: ExperimentCreate) -> ExperimentOut:
    security.require_allowed(db, ctx, "experiments.create")
    _size(body.config, "config")
    if body.dataset_version_id is not None:
        _version_exists(db, ctx, body.dataset_version_id)
    e = Experiment(tenant_id=ctx.tenant_id, title=body.title, question=body.question, hypothesis=body.hypothesis,
                   references=body.references, baseline=body.baseline, config=body.config,
                   dataset_version_id=body.dataset_version_id, metrics=body.metrics, executor=body.executor,
                   project_id=body.project_id, status="draft", limitations="", created_by=ctx.user_id)
    db.add(e)
    db.flush()
    audit.record(db, ctx, "experiment.create", resource_type="experiment", resource_id=e.id,
                 details={"title": e.title, "executor": e.executor})
    return exp_outs(db, ctx, [e])[0]


def list_experiments(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
                     q: str | None) -> tuple[list[ExperimentOut], str | None]:
    stmt = select(Experiment).where(Experiment.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(Experiment.status == status)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(func.lower(Experiment.title).like(like) | func.lower(Experiment.question).like(like)
                          | func.lower(Experiment.hypothesis).like(like))
    rows, nxt = paginate(db, stmt, Experiment, limit=limit, cursor=cursor)
    return exp_outs(db, ctx, rows), nxt


def get(db: Session, ctx: AuthContext, eid: uuid.UUID) -> ExperimentOut:
    return exp_outs(db, ctx, [_exp(db, ctx, eid)])[0]


def update(db: Session, ctx: AuthContext, eid: uuid.UUID, body: ExperimentUpdate) -> ExperimentOut:
    security.require_allowed(db, ctx, "experiments.update")
    e = _exp(db, ctx, eid)
    if e.status != "draft":
        raise Conflict(f"Experiment is '{e.status}': only draft experiments can be edited (completed records are immutable)")
    changes = body.model_dump(exclude_none=True)
    if "config" in changes:
        _size(changes["config"], "config")
    for k, v in changes.items():
        setattr(e, k, v)
    db.flush()
    audit.record(db, ctx, "experiment.update", resource_type="experiment", resource_id=e.id,
                 details={"fields": sorted(changes)})
    return exp_outs(db, ctx, [e])[0]


# ---- runs -------------------------------------------------------------------------------------------------------------
def _start(db: Session, ctx: AuthContext, e: Experiment, *, seed: int, config: dict[str, Any],
           reproduction_of: uuid.UUID | None, engine: Any, action: str) -> ExperimentRun:
    if e.status == "completed":
        raise Conflict("Experiment is completed and immutable; create a new experiment instead")
    reason = executor_unavailable_reason(e.executor)
    if reason:
        if e.executor == "manual":
            raise Conflict(reason)
        raise Unavailable(reason)
    security.require_allowed(db, ctx, action.replace("experiment.", "experiments."), str(e.id))
    run = ExperimentRun(tenant_id=ctx.tenant_id, experiment_id=e.id, state="queued", seed=seed, config=config,
                        results={}, reproduction_of=reproduction_of)
    db.add(run)
    e.status = "running"
    db.flush()
    audit.record(db, ctx, action, resource_type="experiment_run", resource_id=run.id,
                 details={"experiment_id": str(e.id), "seed": seed, "reproduction_of": str(reproduction_of or "")})
    task = tasks_service.submit(db, ctx, TaskCreate(
        kind=TASK_KIND, title=f"Experiment run: {e.title}"[:200], input={"run_id": str(run.id)}), engine)
    run.task_id = task.id
    db.flush()
    return run


def start_run(db: Session, ctx: AuthContext, eid: uuid.UUID, body: RunCreate, engine: Any) -> RunOut:
    e = _exp(db, ctx, eid)
    cfg = {**(e.config or {}), **body.config_overrides}
    _size(cfg, "config")
    return run_out(_start(db, ctx, e, seed=body.seed, config=cfg, reproduction_of=None, engine=engine,
                          action="experiment.run"))


def list_runs(db: Session, ctx: AuthContext, eid: uuid.UUID) -> list[RunOut]:
    _exp(db, ctx, eid)
    rows = db.execute(select(ExperimentRun).where(ExperimentRun.experiment_id == eid, ExperimentRun.tenant_id == ctx.tenant_id)
                      .order_by(ExperimentRun.created_at.desc(), ExperimentRun.id.desc())).scalars()
    return [run_out(r) for r in rows]


def get_run(db: Session, ctx: AuthContext, rid: uuid.UUID) -> RunOut:
    return run_out(_run(db, ctx, rid))


def _succeeded_original(db: Session, ctx: AuthContext, eid: uuid.UUID) -> ExperimentRun:
    r = db.execute(select(ExperimentRun).where(
        ExperimentRun.experiment_id == eid, ExperimentRun.tenant_id == ctx.tenant_id, ExperimentRun.state == "succeeded",
        ExperimentRun.reproduction_of.is_(None)).order_by(ExperimentRun.created_at.desc()).limit(1)).scalar_one_or_none()
    if r is None:
        raise Conflict("No succeeded original run to reproduce")
    return r


def reproduce(db: Session, ctx: AuthContext, eid: uuid.UUID, engine: Any) -> ReproduceOut:
    e = _exp(db, ctx, eid)
    orig = _succeeded_original(db, ctx, eid)
    run = _start(db, ctx, e, seed=orig.seed, config=dict(orig.config or {}), reproduction_of=orig.id, engine=engine,
                 action="experiment.reproduce")
    return ReproduceOut(original_run_id=orig.id, new_run_id=run.id, task_id=run.task_id)


def reproduction_check(db: Session, ctx: AuthContext, rid: uuid.UUID) -> ReproductionCheckOut:
    r = _run(db, ctx, rid)
    repro_run: ExperimentRun | None
    if r.reproduction_of is not None:
        repro_run, orig = r, _run(db, ctx, r.reproduction_of)
    else:
        orig = r
        repro_run = db.execute(select(ExperimentRun).where(
            ExperimentRun.reproduction_of == r.id, ExperimentRun.tenant_id == ctx.tenant_id,
            ExperimentRun.state == "succeeded").order_by(ExperimentRun.finished_at.desc()).limit(1)).scalar_one_or_none()
        if repro_run is None:
            raise NotFound("No finished reproduction run exists for this run")
    if repro_run.state != "succeeded" or orig.state != "succeeded":
        raise Conflict("Both the original and the reproduction run must have succeeded to compare")
    diffs, ok = compare_results(orig.results or {}, repro_run.results or {})
    same_env = bool(orig.repro and repro_run.repro and orig.repro.get("env_hash") == repro_run.repro.get("env_hash"))
    return ReproductionCheckOut(original_run_id=orig.id, reproduction_run_id=repro_run.id, reproducible=ok,
                                same_env_hash=same_env, metric_diffs=diffs, tolerance=TOLERANCE)


def complete(db: Session, ctx: AuthContext, eid: uuid.UUID, body: CompleteIn) -> ExperimentOut:
    security.require_allowed(db, ctx, "experiments.complete", str(eid))
    e = _exp(db, ctx, eid)
    if e.status == "completed":
        raise Conflict("Experiment is already completed")
    active = db.execute(select(func.count()).select_from(ExperimentRun).where(
        ExperimentRun.experiment_id == eid, ExperimentRun.tenant_id == ctx.tenant_id,
        ExperimentRun.state.in_(("queued", "running")))).scalar_one()
    if active:
        raise Conflict("Runs are still queued or running")
    ids = list(dict.fromkeys(body.based_on_run_ids))
    ok = db.execute(select(ExperimentRun.id).where(
        ExperimentRun.id.in_(ids), ExperimentRun.experiment_id == eid, ExperimentRun.tenant_id == ctx.tenant_id,
        ExperimentRun.state == "succeeded")).scalars().all()
    if len(ok) != len(ids):
        raise ValidationFailed("based_on_run_ids must all be succeeded runs of this experiment")
    e.conclusion, e.limitations = body.conclusion, body.limitations
    e.based_on_run_ids = [str(i) for i in ids]
    e.status, e.completed_at = "completed", utcnow()
    db.flush()
    audit.record(db, ctx, "experiment.complete", resource_type="experiment", resource_id=e.id,
                 details={"based_on_run_ids": [str(i) for i in ids]})
    return exp_outs(db, ctx, [e])[0]


# ---- datasets ---------------------------------------------------------------------------------------------------------
def create_dataset(db: Session, ctx: AuthContext, body: DatasetCreate) -> DatasetOut:
    security.require_allowed(db, ctx, "experiments.dataset")
    dup = db.execute(select(ExpDataset.id).where(ExpDataset.tenant_id == ctx.tenant_id, ExpDataset.name == body.name)).first()
    if dup:
        raise Conflict("A dataset with this name already exists")
    d = ExpDataset(tenant_id=ctx.tenant_id, name=body.name, description=body.description, license=body.license,
                   source=body.source, latest_version=0, created_by=ctx.user_id)
    db.add(d)
    db.flush()
    audit.record(db, ctx, "experiment.dataset.create", resource_type="experiment_dataset", resource_id=d.id,
                 details={"name": d.name, "license": d.license})
    return _ds_out(d)


def list_datasets(db: Session, ctx: AuthContext) -> list[DatasetOut]:
    rows = db.execute(select(ExpDataset).where(ExpDataset.tenant_id == ctx.tenant_id)
                      .order_by(ExpDataset.created_at.desc(), ExpDataset.id.desc())).scalars()
    return [_ds_out(d) for d in rows]


def list_versions(db: Session, ctx: AuthContext, did: uuid.UUID) -> list[DatasetVersionOut]:
    _dataset(db, ctx, did)
    rows = db.execute(select(ExpDatasetVersion).where(ExpDatasetVersion.dataset_id == did,
                                                      ExpDatasetVersion.tenant_id == ctx.tenant_id)
                      .order_by(ExpDatasetVersion.version.desc())).scalars()
    return [_ver_out(v) for v in rows]


def add_version(db: Session, ctx: AuthContext, did: uuid.UUID, body: DatasetVersionCreate) -> DatasetVersionOut:
    security.require_allowed(db, ctx, "experiments.dataset")
    d = _dataset(db, ctx, did)
    ref = body.content_ref
    if ref.startswith(("/", "~")) or ".." in ref.replace("\\", "/").split("/") or "\x00" in ref:
        raise ValidationFailed("content_ref must be an object id, a relative path under datasets/, or an inline marker")
    d.latest_version += 1
    v = ExpDatasetVersion(tenant_id=ctx.tenant_id, dataset_id=d.id, version=d.latest_version, content_ref=ref,
                          sha256=body.sha256, row_count=body.row_count, notes=body.notes)
    db.add(v)
    db.flush()
    audit.record(db, ctx, "experiment.dataset.version.create", resource_type="experiment_dataset", resource_id=d.id,
                 details={"version": v.version, "sha256": v.sha256})
    return _ver_out(v)


# ---- progress ---------------------------------------------------------------------------------------------------------
def progress(db: Session, ctx: AuthContext) -> ProgressOut:
    by = dict(db.execute(select(Experiment.status, func.count()).where(Experiment.tenant_id == ctx.tenant_id)
                         .group_by(Experiment.status)).all())
    ids = list(db.execute(select(Experiment.id).where(Experiment.tenant_id == ctx.tenant_id)).scalars())
    _counts, repro = _extras(db, ctx, ids)
    total = sum(by.values())
    reproducible = sum(1 for v in repro.values() if v)
    recent = db.execute(select(Experiment).where(Experiment.tenant_id == ctx.tenant_id)
                        .order_by(Experiment.updated_at.desc(), Experiment.id.desc()).limit(10)).scalars()
    return ProgressOut(
        total=total, draft=by.get("draft", 0), ongoing=by.get("running", 0), completed=by.get("completed", 0),
        failed=by.get("failed", 0), reproducible=reproducible, not_yet_reproduced=total - len(repro),
        recent=[{"id": str(e.id), "title": e.title, "status": e.status, "updated_at": e.updated_at.isoformat()}
                for e in recent])


# ---- executor side (task handler) -------------------------------------------------------------------------------------
def refresh_status(db: Session, e: Experiment) -> None:
    """After a run ends: still-running if any run is active or succeeded; failed if nothing succeeded."""
    if e.status == "completed":
        return
    db.flush()
    states = set(db.execute(select(ExperimentRun.state).where(ExperimentRun.experiment_id == e.id,
                                                              ExperimentRun.tenant_id == e.tenant_id)).scalars())
    e.status = "running" if states & {"queued", "running", "succeeded"} else "failed"


# ---- synchronous API for in-process callers (discovery's `experiments` seam) --------------------------------------------
create_experiment = create
complete_experiment = complete


def _resolve_sim_config(db: Session, ctx: AuthContext, cfg: dict[str, Any]) -> dict[str, Any]:
    """A `scenario_id` in the config supplies domain/params of that (tenant-scoped) scenario when not given explicitly."""
    sid = cfg.get("scenario_id")
    if not sid or cfg.get("domain"):
        return cfg
    try:
        from ..sim_core.service import get_scenario
        sc = get_scenario(db, ctx, uuid.UUID(str(sid)))
    except (ImportError, ValueError, NotFound):
        return cfg
    return {**cfg, "domain": sc.domain, "params": {**(sc.parameters or {}), **(cfg.get("params") or {})}}


def run_experiment_sync(db: Session, ctx: AuthContext, eid: uuid.UUID, *, seed: int = 0) -> RunOut:
    """Run the experiment's executor inline and persist a real ExperimentRun (succeeded, or failed with the error).

    Same guards as `start_run` (completed/manual/unavailable executor, authorization) but no task is queued."""
    e = _exp(db, ctx, eid)
    if e.status == "completed":
        raise Conflict("Experiment is completed and immutable; create a new experiment instead")
    reason = executor_unavailable_reason(e.executor)
    if reason:
        if e.executor == "manual":
            raise Conflict(reason)
        raise Unavailable(reason)
    security.require_allowed(db, ctx, "experiments.run", str(e.id))
    fn = registry.get_plugin(PLUGIN_EXPERIMENT_EXECUTOR, e.executor)
    cfg = _resolve_sim_config(db, ctx, dict(e.config or {}))
    _size(cfg, "config")
    run = ExperimentRun(tenant_id=ctx.tenant_id, experiment_id=e.id, state="running", seed=seed, config=cfg, results={})
    db.add(run)
    db.flush()
    audit.record(db, ctx, "experiment.run", resource_type="experiment_run", resource_id=run.id,
                 details={"experiment_id": str(e.id), "seed": seed, "sync": True})
    exp_d: dict[str, Any] = {c: getattr(e, c) for c in ("title", "question", "hypothesis", "baseline", "metrics",
                                                          "references", "executor")}
    exp_d.update(id=str(e.id), dataset_version=None)
    try:
        out = fn(exp_d, cfg, seed, lambda: None)  # type: ignore[misc]
        results = out.get("results")
        if not isinstance(results, dict):
            raise TypeError("executor must return {'results': dict}")
        json.dumps(results)
    except Exception as exc:  # noqa: BLE001 - recorded on the run, never hidden
        run.state, run.error, run.finished_at = "failed", f"{type(exc).__name__}: {exc}"[:2000], utcnow()
    else:
        run.state, run.results, run.finished_at = "succeeded", results, utcnow()
        run.simulated = bool(out.get("simulated"))
        run.repro = repro_info(seed, cfg, e.dataset_version_id, out.get("code_ref"))
    refresh_status(db, e)
    return run_out(run)
