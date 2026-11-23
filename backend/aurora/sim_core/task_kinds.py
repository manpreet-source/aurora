"""Task kind `simulation.run`: executes a queued run record (seeded, via sim_domain plugins)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from .engine import execute_run
from .models import SimRun


class SimRunTaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = SimRunTaskIn.model_validate(inp)
    tid = ctx.auth.tenant_id
    # NB: emit.progress opens its own write transaction; calling it inside emit.session() would self-deadlock on SQLite.
    emit.progress(0.1, "running simulation")
    with emit.session() as db:
        r = db.execute(select(SimRun).where(SimRun.id == p.run_id, SimRun.tenant_id == tid)).scalar_one_or_none()
        if r is None:
            raise LookupError("simulation run not found")
        if r.state not in ("queued", "running"):
            return {"run_id": str(r.id), "state": r.state, "simulated": True}
        try:
            ctx.check()
        except Cancelled:
            r.state, r.error = "cancelled", "cancelled"
            return {"run_id": str(r.id), "state": "cancelled", "simulated": True}
        try:
            execute_run(r)
        finally:
            state = r.state
    emit.progress(1.0, state)
    return {"run_id": str(p.run_id), "state": state, "simulated": True, "mode": "simulation"}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="simulation.run", handler=handle, description="Execute a stored simulation run (model, not reality)",
                 input_schema=SimRunTaskIn.model_json_schema(), risk_level=RiskLevel.low,
                 maturity=Maturity.simulated, input_model=SimRunTaskIn, required_permission="sim:run",
                 compute_class=False),
]
