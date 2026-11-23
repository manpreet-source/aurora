"""Task kind `documents.ingest`."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


class IngestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: uuid.UUID


def ingest_handler(ctx: ExecutionContext, task: TaskContext, input: dict[str, Any],  # noqa: A002
                   emit: TaskEmitterLike) -> dict[str, Any]:
    p = IngestIn.model_validate(input)
    emit.step(0, "ingest pipeline", "running")
    with emit.session() as db:
        result = service.run_pipeline(db, ctx.auth, p.document_id, check=ctx.check)
    emit.step(0, "ingest pipeline", "succeeded", result.get("status"))
    emit.progress(1.0, f"document {result.get('status')}")
    return result


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind=service.TASK_KIND, handler=ingest_handler,
                 description="Validate, extract, chunk, dedup, classify, embed and store one document",
                 input_schema=IngestIn.model_json_schema(), risk_level=RiskLevel.low, maturity=Maturity.implemented,
                 input_model=IngestIn),
]
