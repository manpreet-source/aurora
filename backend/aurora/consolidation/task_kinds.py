"""Task kind `consolidation.run`: executes a persisted ConsolidationRun (default dry-run, report only)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select

from ..clock import utcnow
from ..contracts.common import RiskLevel
from ..contracts.consolidation import ConsolidationKind, RunState
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from ..errors import NotFound
from . import service
from .models import ConsolidationRun


class RunTaskInput(BaseModel):
    run_id: uuid.UUID
    kind: ConsolidationKind = ConsolidationKind.all
    dry_run: bool = True
    similarity_threshold: float = Field(default=0.92, ge=0.5, le=1.0)


def _load(db: Any, tenant_id: uuid.UUID, run_id: uuid.UUID) -> ConsolidationRun:
    run = db.execute(select(ConsolidationRun).where(ConsolidationRun.id == run_id,
                                                    ConsolidationRun.tenant_id == tenant_id)).scalar_one_or_none()
    if run is None:
        raise NotFound("Consolidation run not found")
    return run


def run_handler(ctx: ExecutionContext, tctx: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    run_id = uuid.UUID(str(inp["run_id"]))
    tenant = ctx.auth.tenant_id
    with emit.session() as db:
        run = _load(db, tenant, run_id)
        run.state, run.error, run.task_id = RunState.running.value, None, tctx.task_id
    progress: list[tuple[float, str]] = []  # emitted after the session closes: a second writer inside it would lock SQLite
    try:
        with emit.session() as db:
            run = _load(db, tenant, run_id)
            summary = service.execute_run(db, ctx.auth, run, ctx.check, lambda v, m: progress.append((v, m)))
            run.summary, run.state, run.finished_at = summary, RunState.succeeded.value, utcnow()
        for v, m in progress:
            emit.progress(v, m)
    except BaseException as exc:  # noqa: BLE001  (includes cancellation: recorded, then re-raised to the task engine)
        with emit.session() as db:
            run = _load(db, tenant, run_id)
            run.state, run.error, run.finished_at = RunState.failed.value, f"{type(exc).__name__}: {exc}"[:500], utcnow()
        raise
    return {"run_id": str(run_id), "summary": summary}


class ScheduledIn(BaseModel):
    kind: ConsolidationKind = ConsolidationKind.all
    dry_run: bool = True
    similarity_threshold: float = Field(default=0.92, ge=0.5, le=1.0)


def scheduled_handler(ctx: ExecutionContext, tctx: TaskContext, inp: dict[str, Any],
                      emit: TaskEmitterLike) -> dict[str, Any]:
    """Scheduler entry: creates the ConsolidationRun row itself (a schedule has no pre-made run), then executes it."""
    p = ScheduledIn.model_validate(inp)
    if not p.dry_run and not service._can_manage_memory(ctx.auth):  # noqa: SLF001
        raise PermissionError("non-dry-run consolidation requires memory:manage")
    with emit.session() as db:
        run = ConsolidationRun(tenant_id=ctx.auth.tenant_id, kind=p.kind.value, state=RunState.queued.value,
                               dry_run=p.dry_run, similarity_threshold=p.similarity_threshold, summary={},
                               created_by=ctx.auth.user_id, task_id=tctx.task_id)
        db.add(run)
        db.flush()
        run_id = run.id
    return run_handler(ctx, tctx, {"run_id": str(run_id), "kind": p.kind.value, "dry_run": p.dry_run,
                                   "similarity_threshold": p.similarity_threshold}, emit)


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="consolidation.run", handler=run_handler, risk_level=RiskLevel.medium,
                 description="Memory consolidation: duplicates, contradictions, freshness, poisoning review (dry-run by default)",
                 input_schema=RunTaskInput.model_json_schema(), input_model=RunTaskInput,
                 required_permission="consolidation:manage"),
    TaskKindSpec(kind="consolidation.scheduled", handler=scheduled_handler, risk_level=RiskLevel.medium,
                 description="Scheduler entry for memory consolidation (creates its run row; dry-run by default)",
                 input_schema=ScheduledIn.model_json_schema(), input_model=ScheduledIn,
                 required_permission="consolidation:manage"),
]
