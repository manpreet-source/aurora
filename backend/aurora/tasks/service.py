"""Task persistence, lifecycle (central `transition`), events and queries. All DB access for the module lives here."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING, Any, cast

from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.budgets import BudgetCreate, BudgetPeriod, BudgetScope
from ..contracts.common import AuthContext
from ..contracts.tasks import (
    TERMINAL_STATUSES,
    TRANSITIONS,
    TaskCreate,
    TaskDetail,
    TaskEventOut,
    TaskKindOut,
    TaskOut,
    TaskStats,
    TaskStatus,
    TaskStepOut,
)
from ..errors import BadRequest, Conflict, Forbidden, NotFound, ValidationFailed
from ..pagination import paginate
from . import gates, kinds
from .models import TasksEvent, TasksStep, TasksTask

if TYPE_CHECKING:
    from ..contracts.tasks import WorkflowEngine

log = logging.getLogger("aurora.tasks")

MAX_EVENTS_LIMIT = 1000


# ------------------------------------------------------------------ mapping / access
def to_out(t: TasksTask) -> TaskOut:
    return TaskOut(id=t.id, kind=t.kind, title=t.title, status=TaskStatus(t.status), priority=t.priority,
                   progress=t.progress, created_by=t.created_by, input=t.input or {}, result=t.result,
                   error=t.error, attempt=t.attempt, checkpoint=t.checkpoint, created_at=t.created_at,
                   started_at=t.started_at, finished_at=t.finished_at, updated_at=t.updated_at)


def auth_for(t: TasksTask) -> AuthContext:
    """Rebuild the execution identity from the submit-time snapshot (never broader than the submitter's)."""
    snap = t.permissions or {}
    return AuthContext(user_id=t.created_by, tenant_id=t.tenant_id, email=snap.get("email", ""),
                       roles=list(snap.get("roles", [])), permissions=frozenset(snap.get("permissions", [])),
                       request_id=snap.get("request_id"))


def live_auth(db: Session, t: TasksTask) -> AuthContext | None:
    """Execution identity re-derived from CURRENT user state: None if the user/tenant is inactive;
    permissions are the submit-time snapshot intersected with the user's current role permissions."""
    from ..core_auth.models import Tenant, User
    from ..core_auth.service import permissions_of
    snap = auth_for(t)
    user = db.execute(select(User).where(User.id == t.created_by, User.tenant_id == t.tenant_id)).scalar_one_or_none()
    tenant = db.get(Tenant, t.tenant_id)
    if user is None:  # no account row (only test/override identities): nothing to re-derive from
        return snap if tenant is None or tenant.is_active else None
    if not user.is_active or (tenant is not None and not tenant.is_active):
        return None
    current = permissions_of(db, t.tenant_id, list(user.roles))
    perms = snap.permissions if "*" in current else frozenset(p for p in snap.permissions if p in current)
    return AuthContext(user_id=snap.user_id, tenant_id=snap.tenant_id, email=snap.email, roles=list(user.roles),
                       permissions=perms, request_id=snap.request_id)


def can_see_all(ctx: AuthContext) -> bool:
    return ctx.can("tasks:manage")


def get_task(db: Session, ctx: AuthContext, task_id: uuid.UUID) -> TasksTask:
    t = db.execute(select(TasksTask).where(TasksTask.id == task_id,
                                           TasksTask.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if t is None or (t.created_by != ctx.user_id and not can_see_all(ctx)):
        raise NotFound("Task not found")  # 404, not 403: do not reveal other users' task ids
    return t


# ------------------------------------------------------------------ events / steps / state writes
def _locked_task(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID) -> TasksTask:
    t = db.execute(select(TasksTask).where(TasksTask.id == task_id,
                                           TasksTask.tenant_id == tenant_id)).scalar_one_or_none()
    if t is None:
        raise NotFound("Task not found")
    return t


def append_event_by_id(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID, type_: str, data: dict[str, Any],
                       **task_fields: Any) -> TaskEventOut:
    """Atomically allocate the next per-task seq (UPDATE ... +1 serialises concurrent writers), insert the event
    and optionally update task columns, in the caller's transaction."""
    now = utcnow()
    res = cast("CursorResult[Any]", db.execute(update(TasksTask).where(TasksTask.id == task_id, TasksTask.tenant_id == tenant_id)
                     .values(event_seq=TasksTask.event_seq + 1, updated_at=now, **task_fields)
                     .execution_options(synchronize_session=False)))
    if res.rowcount != 1:
        raise NotFound("Task not found")
    seq = db.execute(select(TasksTask.event_seq).where(TasksTask.id == task_id,
                                                       TasksTask.tenant_id == tenant_id)).scalar_one()
    ev = TasksEvent(tenant_id=tenant_id, task_id=task_id, seq=seq, type=type_, data=data, ts=now)
    db.add(ev)
    db.flush()
    return event_out(ev)


def event_out(e: TasksEvent) -> TaskEventOut:
    return TaskEventOut(seq=e.seq, task_id=e.task_id, type=e.type, data=e.data or {}, ts=e.ts)


def upsert_step(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID, index: int, name: str, status: str,
                detail: str | None) -> None:
    now = utcnow()
    s = db.execute(select(TasksStep).where(TasksStep.task_id == task_id, TasksStep.index == index,
                                           TasksStep.tenant_id == tenant_id)).scalar_one_or_none()
    if s is None:
        s = TasksStep(tenant_id=tenant_id, task_id=task_id, index=index, name=name, status=status,
                      started_at=now)
        db.add(s)
    s.name, s.status = name, status
    if detail is not None:
        s.detail = detail[:2000]
    if status in ("succeeded", "failed", "skipped", "cancelled"):
        s.finished_at = now
    db.flush()


def save_checkpoint(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID, data: dict[str, Any]) -> None:
    db.execute(update(TasksTask).where(TasksTask.id == task_id, TasksTask.tenant_id == tenant_id)
               .values(checkpoint=data, heartbeat_at=utcnow()).execution_options(synchronize_session=False))


def save_meta(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID, *, model: dict[str, Any] | None,
              score: float | None) -> None:
    values: dict[str, Any] = {}
    if model is not None:
        values["model_info"] = model
    if score is not None:
        values["score"] = float(score)
    if values:
        db.execute(update(TasksTask).where(TasksTask.id == task_id, TasksTask.tenant_id == tenant_id)
                   .values(**values).execution_options(synchronize_session=False))


# ------------------------------------------------------------------ lifecycle
def transition(db: Session, task: TasksTask, to: TaskStatus, *, error: str | None = None,
               result: dict[str, Any] | None = None, message: str | None = None,
               **fields: Any) -> TasksTask:
    """The ONLY place a task's status changes. Validates against contracts.tasks.TRANSITIONS, applies it with a
    compare-and-set UPDATE (a concurrent change -> 409), writes a `status` event, and refreshes `task`."""
    frm = TaskStatus(task.status)
    if to not in TRANSITIONS[frm]:
        raise Conflict(f"Cannot move task from '{frm}' to '{to}'",
                       details={"from": frm.value, "to": to.value,
                                "allowed": sorted(s.value for s in TRANSITIONS[frm])})
    now = utcnow()
    values: dict[str, Any] = {"status": to.value, "updated_at": now, **fields}
    if to == TaskStatus.running:
        values.setdefault("started_at", task.started_at or now)
        values["finished_at"] = None
        values["heartbeat_at"] = now
        values["error"] = None
    elif to in TERMINAL_STATUSES:
        values["finished_at"] = now
        if to == TaskStatus.succeeded:
            values["progress"] = 1.0
    elif to == TaskStatus.queued:
        values.update(finished_at=None, error=None, cancel_requested=False)
    if error is not None:
        values["error"] = error[:2000]
    if result is not None:
        values["result"] = result
    res = cast("CursorResult[Any]", db.execute(update(TasksTask).where(TasksTask.id == task.id, TasksTask.tenant_id == task.tenant_id,
                                             TasksTask.status == frm.value).values(**values)
                     .execution_options(synchronize_session=False)))
    if res.rowcount != 1:
        raise Conflict("Task state changed concurrently; reload and retry")
    db.refresh(task)
    data: dict[str, Any] = {"status": to.value}
    if message:
        data["message"] = message
    append_event_by_id(db, task.tenant_id, task.id, "status", data)
    if to == TaskStatus.failed:
        append_event_by_id(db, task.tenant_id, task.id, "error", {"message": task.error or "failed"})
    elif to == TaskStatus.succeeded and result is not None:
        append_event_by_id(db, task.tenant_id, task.id, "result", result)
    db.refresh(task)
    return task


def _audit(db: Session, ctx: AuthContext | None, action: str, task: TasksTask, outcome: str = "success",
           **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="task", resource_id=task.id, outcome=outcome,
                 tenant_id=task.tenant_id, details={"kind": task.kind, **details})


def audit_failure(db: Session, task: TasksTask, reason: str) -> None:
    """Worker-side `task.fail` audit (no request ctx; acts as the submitter, details carry no input)."""
    audit.record(db, None, "task.fail", resource_type="task", resource_id=task.id, outcome="failure",
                 tenant_id=task.tenant_id, actor_id=task.created_by,
                 details={"kind": task.kind, "attempt": task.attempt, "error": reason[:300]})


def submit(db: Session, ctx: AuthContext, body: TaskCreate, engine: WorkflowEngine | None) -> TaskOut:
    kind = kinds.get_kind(body.kind)
    if kind is None:
        raise ValidationFailed(f"Unknown task kind '{body.kind}'",
                               details={"registered": [k.kind for k in kinds.list_kinds()]})
    if kind.required_permission and not ctx.can(kind.required_permission):
        raise Forbidden(f"Task kind '{kind.kind}' requires permission {kind.required_permission}")
    input_data = body.input
    if kind.input_model is not None:
        try:
            input_data = kind.input_model.model_validate(body.input).model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            errs = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"], "type": e["type"]}
                    for e in exc.errors(include_url=False, include_input=False, include_context=False)]
            raise ValidationFailed("Invalid task input", details={"errors": errs}) from exc
    gates.assert_not_stopped(db, ctx)
    budget = body.budget.model_dump(exclude_none=True) if body.budget else None
    t = TasksTask(
        tenant_id=ctx.tenant_id, created_by=ctx.user_id, kind=kind.kind, title=body.title, status="queued",
        priority=body.priority, input=input_data, budget=budget or None, agents=[],
        permissions={"email": ctx.email, "roles": list(ctx.roles), "permissions": sorted(ctx.permissions),
                     "request_id": ctx.request_id})
    db.add(t)
    db.flush()
    if budget and any(budget.get(k) is not None for k in ("max_tokens", "max_cost_usd", "max_seconds")):
        budgets = gates._load("budgets")
        if budgets is not None:  # task-scoped hard budget, enforced by the gateway on every call with task_id
            budgets.create_budget(db, ctx, BudgetCreate(
                scope=BudgetScope.task, scope_id=t.id, period=BudgetPeriod.lifetime,
                max_tokens=budget.get("max_tokens"), max_cost_usd=budget.get("max_cost_usd"),
                max_seconds=budget.get("max_seconds"), hard_limit=True))
    append_event_by_id(db, t.tenant_id, t.id, "status", {"status": "queued"})
    _audit(db, ctx, "task.submit", t, priority=t.priority)
    db.commit()  # the runner must be able to see the row before it is woken
    db.refresh(t)
    if engine is not None:
        engine.submit(t.id)
    return to_out(t)


def cancel(db: Session, ctx: AuthContext, task_id: uuid.UUID, engine: WorkflowEngine | None) -> TaskOut:
    t = get_task(db, ctx, task_id)
    st = TaskStatus(t.status)
    if st == TaskStatus.running:
        db.execute(update(TasksTask).where(TasksTask.id == t.id, TasksTask.tenant_id == t.tenant_id)
                   .values(cancel_requested=True).execution_options(synchronize_session=False))
        append_event_by_id(db, t.tenant_id, t.id, "log", {"level": "info", "message": "cancel requested"})
        _audit(db, ctx, "task.cancel", t, phase="requested")
        db.commit()
        if engine is not None:
            engine.cancel(t.id)
        db.refresh(t)
        return to_out(t)
    transition(db, t, TaskStatus.cancelled, message="cancelled by user")  # 409 for terminal / failed
    _audit(db, ctx, "task.cancel", t, phase="immediate")
    db.commit()
    if engine is not None:
        engine.cancel(t.id)
    return to_out(t)


RESUMABLE = frozenset({TaskStatus.paused, TaskStatus.interrupted, TaskStatus.failed})


def resume(db: Session, ctx: AuthContext, task_id: uuid.UUID, engine: WorkflowEngine | None) -> TaskOut:
    t = get_task(db, ctx, task_id)
    st = TaskStatus(t.status)
    lease: Any = None
    if st in RESUMABLE:
        gates.assert_not_stopped(db, ctx)
        transition(db, t, TaskStatus.queued, message="resumed from checkpoint")
    elif st == TaskStatus.waiting_approval:
        gates.assert_not_stopped(db, ctx)
        # the resumed run starts immediately, so it must take a compute lease and a worker slot like any start
        if engine is not None and not engine.has_capacity():
            raise Conflict("No worker slot is free; retry the resume shortly", details={"reason": "max_workers"})
        free, lease = gates.acquire_lease(db, ctx, str(t.id))
        if not free:
            raise Conflict("Compute limit reached for this tenant; retry the resume when a task finishes",
                           details={"reason": "max_concurrent_tasks"})
        try:
            transition(db, t, TaskStatus.running, message="resumed after approval", error=None)
        except Exception:
            gates.release_lease(db, ctx, lease)
            raise
    else:
        raise Conflict(f"Task in status '{st}' cannot be resumed",
                       details={"resumable": sorted(s.value for s in RESUMABLE | {TaskStatus.waiting_approval})})
    _audit(db, ctx, "task.resume", t, from_status=st.value)
    db.commit()
    if engine is not None:
        engine.resume(t.id, lease)
    return to_out(t)


# ------------------------------------------------------------------ queries
def list_tasks(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
               kind: str | None, q: str | None) -> tuple[list[TaskOut], str | None]:
    stmt = select(TasksTask).where(TasksTask.tenant_id == ctx.tenant_id)
    if not can_see_all(ctx):
        stmt = stmt.where(TasksTask.created_by == ctx.user_id)
    if status:
        if status not in {s.value for s in TaskStatus}:
            raise ValidationFailed("Unknown status filter", details={"field": "status"})
        stmt = stmt.where(TasksTask.status == status)
    if kind:
        stmt = stmt.where(TasksTask.kind == kind)
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(TasksTask.title.ilike(f"%{esc}%", escape="\\"))
    rows, nxt = paginate(db, stmt, TasksTask, limit=limit, cursor=cursor)
    return [to_out(r) for r in rows], nxt


def detail(db: Session, ctx: AuthContext, task_id: uuid.UUID) -> TaskDetail:
    t = get_task(db, ctx, task_id)
    steps = db.execute(select(TasksStep).where(TasksStep.task_id == t.id, TasksStep.tenant_id == t.tenant_id)
                       .order_by(TasksStep.index)).scalars()
    return TaskDetail(**to_out(t).model_dump(),
                      steps=[TaskStepOut(index=s.index, name=s.name, status=s.status, started_at=s.started_at,
                                         finished_at=s.finished_at, detail=s.detail) for s in steps])


def events(db: Session, ctx: AuthContext, task_id: uuid.UUID, *, after_seq: int = 0,
           limit: int = 200) -> list[TaskEventOut]:
    t = get_task(db, ctx, task_id)
    return events_after(db, t.tenant_id, t.id, after_seq, limit)


def events_after(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID, after_seq: int,
                 limit: int = 200) -> list[TaskEventOut]:
    limit = max(1, min(limit, MAX_EVENTS_LIMIT))
    rows = db.execute(select(TasksEvent).where(TasksEvent.task_id == task_id, TasksEvent.tenant_id == tenant_id,
                                               TasksEvent.seq > after_seq).order_by(TasksEvent.seq)
                      .limit(limit)).scalars()
    return [event_out(e) for e in rows]


def kind_list() -> list[TaskKindOut]:
    return [k.to_out() for k in kinds.list_kinds()]


def _visible(ctx: AuthContext) -> list[Any]:
    conds: list[Any] = [TasksTask.tenant_id == ctx.tenant_id]
    if not can_see_all(ctx):
        conds.append(TasksTask.created_by == ctx.user_id)
    return conds


def counts_by_status(db: Session, ctx: AuthContext) -> dict[str, int]:
    rows = db.execute(select(TasksTask.status, func.count()).where(*_visible(ctx))
                      .group_by(TasksTask.status)).all()
    out = {s.value: 0 for s in TaskStatus}
    out.update({r[0]: r[1] for r in rows})
    return out


def stats(db: Session, ctx: AuthContext) -> TaskStats:
    now = utcnow()
    done = db.execute(select(TasksTask.started_at, TasksTask.finished_at).where(
        *_visible(ctx), TasksTask.status == "succeeded", TasksTask.started_at.is_not(None),
        TasksTask.finished_at.is_not(None))).all()
    durs = [(f - s).total_seconds() for s, f in done if s is not None and f is not None]
    week = now - timedelta(days=7)
    fin = dict(db.execute(select(TasksTask.status, func.count()).where(
        *_visible(ctx), TasksTask.status.in_(["succeeded", "failed"]), TasksTask.finished_at >= week)
        .group_by(TasksTask.status)).all())
    total = sum(fin.values())
    return TaskStats(counts_by_status=counts_by_status(db, ctx),
                     avg_duration_seconds=(sum(durs) / len(durs)) if durs else None,
                     success_rate_7d=(fin.get("succeeded", 0) / total) if total else None)


def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    counts = counts_by_status(db, ctx)
    recent = db.execute(select(TasksTask).where(*_visible(ctx)).order_by(TasksTask.updated_at.desc())
                        .limit(8)).scalars()
    return {"counts_by_status": counts, "running": counts.get("running", 0),
            "recent": [{"id": str(t.id), "title": t.title, "kind": t.kind, "status": t.status,
                        "updated_at": t.updated_at.isoformat()} for t in recent]}


def require_int(value: str | None, name: str) -> int:
    try:
        return int(value) if value not in (None, "") else 0
    except ValueError as exc:
        raise BadRequest(f"{name} must be an integer") from exc
