"""Task kind `quantum.run`: executes a queued quantum job on the local statevector simulator."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service
from .models import QuantumJob


class QuantumRunTaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: uuid.UUID


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = QuantumRunTaskIn.model_validate(inp)
    # NB: emit.progress opens its own write transaction; calling it inside emit.session() would self-deadlock on SQLite.
    emit.progress(0.1, "simulating (classical, no quantum hardware)")
    with emit.session() as db:
        j = db.execute(select(QuantumJob).where(QuantumJob.id == p.job_id,
                                                QuantumJob.tenant_id == ctx.auth.tenant_id)).scalar_one_or_none()
        if j is None:
            raise LookupError("quantum job not found")
        try:
            ctx.check()
        except Cancelled:
            if j.state in service.ACTIVE:
                j.state, j.error = "cancelled", "cancelled"
            return {"job_id": str(j.id), "state": j.state, "simulated": True}
        service.execute_job(j)
        state = j.state
    emit.progress(1.0, state)
    return {"job_id": str(p.job_id), "state": state, "simulated": True, "mode": "simulation"}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="quantum.run", handler=handle, description="Run a stored quantum job (classical simulation only)",
                 input_schema=QuantumRunTaskIn.model_json_schema(), risk_level=RiskLevel.low,
                 maturity=Maturity.simulated, input_model=QuantumRunTaskIn, required_permission="quantum:run"),
]
