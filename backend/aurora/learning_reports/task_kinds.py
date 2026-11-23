"""Task kind `learning.report`: generate a daily/weekly/monthly report from stored records (used by the scheduler)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.learning_reports import Period
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from .service import generate_report


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: Period = Period.daily


def report_handler(ctx: ExecutionContext, tctx: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = ReportIn.model_validate(inp)
    with emit.session() as db:
        row = generate_report(db, ctx.auth.tenant_id, p.period, None, ctx.auth.user_id)
        return {"report_id": str(row.id), "period": p.period.value}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="learning.report", handler=report_handler, risk_level=RiskLevel.low,
                 description="Generate a learning report for a period from stored records",
                 input_schema=ReportIn.model_json_schema(), input_model=ReportIn, required_permission="learning:run"),
]
