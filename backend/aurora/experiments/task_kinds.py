"""Task kind `experiments.run`: executes one stored run through its experiment's executor plugin."""

from __future__ import annotations

import json
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from .. import registry
from ..clock import utcnow
from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service
from .executors import compare_results, repro_info
from .models import ExpDatasetVersion, Experiment, ExperimentRun


class RunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID


def _finish(emit: TaskEmitterLike, rid: uuid.UUID, state: str, *, results: dict[str, Any] | None = None,
            error: str | None = None, simulated: bool = False, code_ref: str | None = None) -> bool | None:
    """Persist the terminal state; returns the reproducibility verdict for finished reproduction runs."""
    verdict: bool | None = None
    with emit.session() as db:
        r = db.execute(select(ExperimentRun).where(ExperimentRun.id == rid)).scalar_one()
        e = db.execute(select(Experiment).where(Experiment.id == r.experiment_id)).scalar_one()
        r.state, r.error, r.finished_at, r.simulated = state, error, utcnow(), simulated
        if state == "succeeded":
            r.results = results or {}
            r.repro = repro_info(r.seed, r.config or {}, e.dataset_version_id, code_ref)
            if r.reproduction_of is not None:
                orig = db.execute(select(ExperimentRun).where(ExperimentRun.id == r.reproduction_of)).scalar_one_or_none()
                if orig is not None and orig.state == "succeeded":
                    verdict = compare_results(orig.results or {}, r.results)[1]
                    r.reproducible = verdict
        service.refresh_status(db, e)
    return verdict


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    rid = RunIn.model_validate(inp).run_id
    with emit.session() as db:
        r = db.execute(select(ExperimentRun).where(ExperimentRun.id == rid)).scalar_one_or_none()
        if r is None:
            raise ValueError("run not found")
        if r.state not in ("queued", "running"):
            return {"run_id": str(rid), "state": r.state, "note": "run already finished"}
        e = db.execute(select(Experiment).where(Experiment.id == r.experiment_id)).scalar_one()
        r.state = "running"
        exp_d: dict[str, Any] = {c: getattr(e, c) for c in ("title", "question", "hypothesis", "baseline", "metrics",
                                                              "references", "executor")}
        exp_d["id"] = str(e.id)
        exp_d["dataset_version"] = None
        if e.dataset_version_id:
            v = db.execute(select(ExpDatasetVersion).where(ExpDatasetVersion.id == e.dataset_version_id)).scalar_one_or_none()
            if v is not None:
                exp_d["dataset_version"] = {"id": str(v.id), "version": v.version, "content_ref": v.content_ref,
                                            "sha256": v.sha256, "row_count": v.row_count}
        executor, seed, config = e.executor, r.seed, dict(r.config or {})
    emit.progress(0.1, f"running executor '{executor}'")
    fn = registry.get_plugin(PLUGIN_EXPERIMENT_EXECUTOR, executor)
    if fn is None:
        _finish(emit, rid, "failed", error=f"experiment executor '{executor}' is unavailable")
        raise RuntimeError(f"experiment executor '{executor}' is unavailable")
    try:
        out = fn(exp_d, config, seed, ctx.check)
        results = out.get("results")
        if not isinstance(results, dict):
            raise TypeError("executor must return {'results': dict}")
        json.dumps(results)
    except Cancelled:
        _finish(emit, rid, "cancelled", error="cancelled")
        raise
    except Exception as exc:  # noqa: BLE001 - recorded on the run, then re-raised so the task fails honestly
        _finish(emit, rid, "failed", error=f"{type(exc).__name__}: {exc}"[:2000])
        raise
    verdict = _finish(emit, rid, "succeeded", results=results, simulated=bool(out.get("simulated")),
                      code_ref=out.get("code_ref"))
    emit.progress(1.0, "done")
    return {"run_id": str(rid), "state": "succeeded", "simulated": bool(out.get("simulated")), "reproducible": verdict}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="experiments.run", handler=handle, description="Execute one experiment run via its executor plugin",
                 input_schema=RunIn.model_json_schema(), risk_level=RiskLevel.medium, maturity=Maturity.implemented,
                 input_model=RunIn, required_permission="experiments:run"),
]
