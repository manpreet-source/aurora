"""Task kind `embeddings.reembed`."""

from __future__ import annotations

from typing import Any

from ..contracts.common import Maturity, RiskLevel
from ..contracts.embeddings import ReembedIn
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


def reembed_handler(ctx: ExecutionContext, task: TaskContext, input: dict[str, Any],  # noqa: A002
                    emit: TaskEmitterLike) -> dict[str, Any]:
    logs: list[str] = []  # emitted after the session closes: a second writer inside it would lock SQLite
    with emit.session() as db:
        result = service.run_reembed(
            db, ctx.auth, input, check=ctx.check,
            progress=lambda v, m: logs.append(m), commit=db.commit)
    for m in logs:
        emit.log("info", m)
    emit.progress(1.0, f"processed {result['processed']} of {result['total']}")
    return result


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="embeddings.reembed", handler=reembed_handler,
                 description="Re-embed stored vectors with a target provider (records model/dim/version)",
                 input_schema=ReembedIn.model_json_schema(), risk_level=RiskLevel.medium,
                 maturity=Maturity.partial, input_model=ReembedIn, required_permission="embeddings:manage"),
]
