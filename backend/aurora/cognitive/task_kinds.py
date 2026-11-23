"""Task kind `cognitive.calibrate`: compute and return the calibration report as a durable task result."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import calibration, service


class CalibrateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_samples: int = Field(default=calibration.DEFAULT_MIN_SAMPLES, ge=1, le=10_000)


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = CalibrateIn.model_validate(inp)
    ctx.check()
    with emit.session() as db:
        report = service.calibration_report(db, ctx.auth, p.min_samples)
    return report.model_dump(mode="json")


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="cognitive.calibrate", handler=handle,
                 description="Compute ECE/Brier/reliability bins from real graded records",
                 input_schema=CalibrateIn.model_json_schema(), risk_level=RiskLevel.low, maturity=Maturity.research,
                 input_model=CalibrateIn, required_permission="cognitive:run"),
]
