"""Task kind `learning.source_scan`: scheduled maintenance of the candidate pipeline (retention enforcement)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


class SourceScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


def scan_handler(ctx: ExecutionContext, tctx: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    """Enforces retention on stored candidates and counts items awaiting review. It does NOT fetch external sources:
    live source adapters are explicit user actions and are unavailable offline; nothing is invented here."""
    with emit.session() as db:
        res = service.purge_expired(db, ctx.auth.tenant_id)
        pending = service.stats(db, ctx.auth).by_status.get("needs_review", 0)
    return {**res, "needs_review": pending, "external_fetch": False,
            "note": "maintenance scan of stored candidates only; no external source was contacted"}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="learning.source_scan", handler=scan_handler, risk_level=RiskLevel.low,
                 description="Retention enforcement + review backlog count for learning-validation candidates",
                 input_schema=SourceScanIn.model_json_schema(), input_model=SourceScanIn,
                 required_permission="learning:run"),
]
