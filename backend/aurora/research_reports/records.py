"""Readers for experiment runs and simulation runs.

Those modules own their tables. A provider registers a service `report_record_reader` (object with
`experiments(db, ids) -> list[dict]` and `simulation_runs(db, ids) -> list[dict]`); otherwise this tries their ORM
models. If neither exists the capability is reported `unavailable` (never invented)."""

from __future__ import annotations

import importlib
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import registry
from ..errors import NotFound, Unavailable

SERVICE_NAME = "report_record_reader"


def _g(row: Any, name: str, default: Any = None) -> Any:
    v = getattr(row, name, default)
    return default if v is None else v


def _model(module: str, names: tuple[str, ...]) -> Any | None:
    try:
        mod = importlib.import_module(module)
    except Exception:  # noqa: BLE001
        return None
    for n in names:
        if hasattr(mod, n):
            return getattr(mod, n)
    return None


def _norm_experiment(e: Any, runs: list[Any]) -> dict[str, Any]:
    return {
        "id": str(e.id), "title": _g(e, "title", ""), "question": _g(e, "question", ""),
        "hypothesis": _g(e, "hypothesis", ""), "references": list(_g(e, "references", [])),
        "baseline": _g(e, "baseline", ""), "config": dict(_g(e, "config", {})), "metrics": list(_g(e, "metrics", [])),
        "executor": _g(e, "executor", ""), "status": str(_g(e, "status", "")), "limitations": _g(e, "limitations", ""),
        "conclusion": _g(e, "conclusion"), "project_id": str(e.project_id) if _g(e, "project_id") else None,
        "reproducible": getattr(e, "reproducible", None),
        "runs": [{"id": str(r.id), "state": str(_g(r, "state", "")), "seed": _g(r, "seed"),
                  "results": dict(_g(r, "results", {})), "simulated": bool(_g(r, "simulated", False)),
                  "error": _g(r, "error"), "repro": _g(r, "repro")} for r in runs],
    }


def load_experiments(db: Session, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    if not ids:
        return []
    svc = registry.get_service(SERVICE_NAME)
    if svc is not None and hasattr(svc, "experiments"):
        out = list(svc.experiments(db, ids))
    else:
        exp_m = _model("aurora.experiments.models", ("Experiment",))
        run_m = _model("aurora.experiments.models", ("ExperimentRun", "Run"))
        if exp_m is None or run_m is None:
            raise Unavailable("Experiments module is not loaded; cannot read experiment runs",
                              details={"capability": "experiments"})
        out = []
        for e in db.execute(select(exp_m).where(exp_m.id.in_(ids))).scalars():
            runs = list(db.execute(select(run_m).where(run_m.experiment_id == e.id).order_by(run_m.created_at)).scalars())
            out.append(_norm_experiment(e, runs))
    found = {str(x["id"]) for x in out}
    missing = [str(i) for i in ids if str(i) not in found]
    if missing:
        raise NotFound("Experiment not found", details={"experiment_ids": missing})
    order = {str(i): n for n, i in enumerate(ids)}
    return sorted(out, key=lambda x: order[str(x["id"])])


def load_simulation_runs(db: Session, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    if not ids:
        return []
    svc = registry.get_service(SERVICE_NAME)
    if svc is not None and hasattr(svc, "simulation_runs"):
        out = list(svc.simulation_runs(db, ids))
    else:
        m = _model("aurora.sim_core.models", ("SimRun", "SimulationRun"))
        if m is None:
            raise Unavailable("Simulation module is not loaded; cannot read simulation runs",
                              details={"capability": "simulation"})
        out = [{"id": str(r.id), "domain": _g(r, "domain", ""), "state": str(_g(r, "state", "")),
                "seed": _g(r, "seed"), "parameters": dict(_g(r, "parameters", {})), "summary": dict(_g(r, "summary", {})),
                "assumptions": _g(r, "assumptions", ""), "error": _g(r, "error"), "mode": "simulation"}
               for r in db.execute(select(m).where(m.id.in_(ids))).scalars()]
    found = {str(x["id"]) for x in out}
    missing = [str(i) for i in ids if str(i) not in found]
    if missing:
        raise NotFound("Simulation run not found", details={"simulation_run_ids": missing})
    order = {str(i): n for n, i in enumerate(ids)}
    return sorted(out, key=lambda x: order[str(x["id"])])
