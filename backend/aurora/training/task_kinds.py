"""Task kind `training.run` (discovered by aurora.tasks via contracts.taskkinds)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from .runner import execute_job


class TrainingRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: uuid.UUID


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = TrainingRunIn.model_validate(inp)
    return execute_job(ctx, emit, p.job_id)


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="training.run", handler=handle,
                 description="Run a demonstration-scale training job (numpy softmax text classifier; CPU only)",
                 input_schema=TrainingRunIn.model_json_schema(), risk_level=RiskLevel.medium,
                 maturity=Maturity.partial, input_model=TrainingRunIn, required_permission="training:run"),
]
