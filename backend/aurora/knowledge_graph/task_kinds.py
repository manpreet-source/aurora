"""Task kind `knowledge_graph.extract`: rule/model extraction as a durable task."""

from __future__ import annotations

from typing import Any

from ..contracts.intelligence import ExecutionContext
from ..contracts.knowledge_graph import ExtractIn
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


def _handle(ctx: ExecutionContext, _task: TaskContext, payload: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    body = ExtractIn.model_validate(payload)
    ctx.check()
    with emit.session() as db:
        out = service.extract(db, ctx.auth, body)
    emit.progress(1.0, "extraction finished")
    return out.model_dump(mode="json")


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="knowledge_graph.extract", handler=_handle, input_model=ExtractIn,
                 description="Extract entities/relationships from memory, papers or text (rules; model only with a real provider).",
                 required_permission="knowledge:write"),
]
