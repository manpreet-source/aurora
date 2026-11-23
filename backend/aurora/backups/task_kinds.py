"""Task kind `backups.create` (discovered by aurora.tasks). Runs under the submitter's identity; policy is checked by the engine."""

from __future__ import annotations

from typing import Any

from ..contracts.backups import BackupCreateIn
from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from . import service


class BackupTaskIn(BackupCreateIn):
    pass


def run_backup(ctx: ExecutionContext, _task: TaskContext, params: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    body = BackupTaskIn.model_validate(params or {})
    ctx.check()
    with emit.session() as db:
        # the task engine already evaluated `task.run.backups.*`; `backup.create` is re-checked inside the service
        out = service.create_backup(db, ctx.auth, body)
    emit.progress(1.0, "backup finished")
    return {"backup_id": str(out.id), "status": out.status.value, "encrypted": out.encrypted,
            "size_bytes": out.size_bytes, "tables": len(out.table_counts), "error": out.error}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="backups.create", handler=run_backup,
                 description="SQLite online backup (encrypted by default); Postgres reported unavailable",
                 input_schema=BackupTaskIn.model_json_schema(), risk_level=RiskLevel.medium,
                 maturity=Maturity.partial, input_model=BackupTaskIn, required_permission="backups:create")]
