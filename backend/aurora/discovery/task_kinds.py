"""Task kind `discovery.run`: advances a discovery project until a review gate, completion, or failure."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


class DiscoveryRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    discovery_id: uuid.UUID


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p_in = DiscoveryRunIn.model_validate(inp)
    emit.step(0, "discovery", "running")
    outcome = "continue"
    n = 0
    while outcome == "continue":
        ctx.check()
        with emit.session() as db:
            outcome = service.run_next_stage(db, ctx.auth, p_in.discovery_id, task_id=task.task_id)
        n += 1
        emit.progress(min(0.95, n / 14))
    with emit.session() as db:
        p = service.get_project(db, ctx.auth, p_in.discovery_id)
        result = {"discovery_id": str(p.id), "status": p.status, "stage": p.current_stage, "stages_run": n,
                  "simulated": bool(p.simulated_components), "simulated_components": list(p.simulated_components)}
    emit.step(0, "discovery", "succeeded", detail=str(result["status"]))
    return result


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="discovery.run", handler=handle,
                 description="Advance a scientific discovery project to the next human review gate or conclusion",
                 input_schema=DiscoveryRunIn.model_json_schema(), risk_level=RiskLevel.medium,
                 maturity=Maturity.research, input_model=DiscoveryRunIn, required_permission="discovery:run"),
]
