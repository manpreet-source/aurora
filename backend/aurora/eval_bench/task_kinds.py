"""Task kind `eval.run` (discovered by aurora.tasks via contracts.taskkinds)."""

from __future__ import annotations

import random
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict

from ..contracts.common import Maturity, RiskLevel
from ..contracts.intelligence import ExecutionContext
from ..contracts.taskkinds import TaskEmitterLike, TaskKindSpec
from ..contracts.tasks import TaskContext
from ..errors import Unavailable
from . import suites
from .models import EvalBenchRun
from .runner import execute_run


class EvalRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID


def handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    p = EvalRunIn.model_validate(inp)
    result = execute_run(ctx, emit, p.run_id)
    if result.get("simulated"):
        result["note"] = "answered by a simulated/fallback model: scores are not capability evidence"
    return result


class ScheduledIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite_keys: list[str] | None = None  # None = every suite that is currently available
    seed: int = 0
    limit_items: int | None = None
    timeout_per_item_seconds: float = 30.0
    agent_key: str | None = None
    label: str = "scheduled benchmark"


def scheduled_handle(ctx: ExecutionContext, task: TaskContext, inp: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    """Scheduler entry: builds the run plan from the real suite catalogue, creates the run row, then executes it.
    Suites that are unavailable (e.g. no sandbox for coding items) are left out and reported, never faked."""
    p = ScheduledIn.model_validate(inp)
    catalog = suites.all_suites()
    wanted = list(dict.fromkeys(p.suite_keys)) if p.suite_keys else sorted(catalog)
    plan: dict[str, dict[str, Any]] = {}
    skipped: dict[str, str] = {}
    for key in wanted:
        s = catalog.get(key)
        ok, why = suites.availability(s) if s is not None else (False, "unknown suite")
        if s is None or not ok:
            skipped[key] = why or "unavailable"
            continue
        ids = sorted(i["id"] for i in s.items)
        if p.limit_items is not None and p.limit_items < len(ids):
            ids = sorted(random.Random(f"{p.seed}:{key}").sample(ids, p.limit_items))  # noqa: S311  # nosec B311 - non-cryptographic use (seeded sampling/jitter)
        plan[key] = {"category": s.category.value, "version": s.version, "total": len(ids), "item_ids": ids}
    if not plan:
        raise Unavailable("No benchmark suite is available to run", details={"skipped": skipped})
    with emit.session() as db:
        run = EvalBenchRun(tenant_id=ctx.auth.tenant_id, label=p.label[:120], state="queued", agent_key=p.agent_key,
                           plan=plan, seed=p.seed, created_by=ctx.auth.user_id, task_id=task.task_id,
                           params={"timeout": p.timeout_per_item_seconds, "limit_items": p.limit_items})
        db.add(run)
        db.flush()
        run_id = run.id
    result = execute_run(ctx, emit, run_id)
    if result.get("simulated"):
        result["note"] = "answered by a simulated/fallback model: scores are not capability evidence"
    return {**result, "skipped_suites": skipped}


KINDS: list[TaskKindSpec] = [
    TaskKindSpec(kind="eval.scheduled", handler=scheduled_handle, risk_level=RiskLevel.medium,
                 maturity=Maturity.implemented, input_schema=ScheduledIn.model_json_schema(), input_model=ScheduledIn,
                 description="Scheduler entry for benchmark runs (plans + creates the run, then executes it)",
                 required_permission="eval:run"),
    TaskKindSpec(kind="eval.run", handler=handle, description="Execute a benchmark run over registered suites",
                 input_schema=EvalRunIn.model_json_schema(), risk_level=RiskLevel.medium, maturity=Maturity.implemented,
                 input_model=EvalRunIn, required_permission="eval:run"),
]
