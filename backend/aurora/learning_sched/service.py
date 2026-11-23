"""Scheduler logic. All durable state lives in learning_job / learning_job_run; execution is delegated to the task
engine via `tasks.service.submit` (the scheduler never runs work itself)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.learning_sched import (
    Cadence,
    FailurePolicy,
    JobBudget,
    JobCreate,
    JobOut,
    JobRunOut,
    JobStatus,
    JobUpdate,
    RunStatus,
)
from ..contracts.tasks import TaskCreate
from ..errors import (
    AppError,
    BudgetExceeded,
    Forbidden,
    NotFound,
    SystemStopped,
    Unavailable,
    ValidationFailed,
)
from . import workflows
from .models import LearningJob, LearningJobRun
from .schedule import next_run_after

log = logging.getLogger("aurora.learning_sched")

IN_FLIGHT = (RunStatus.scheduled.value, RunStatus.running.value)
DISPATCH_GRACE = timedelta(minutes=5)  # a run claimed but without a task this long = dispatch was interrupted


# ------------------------------------------------------------------ mapping
def job_out(j: LearningJob) -> JobOut:
    return JobOut(
        id=j.id, name=j.name, workflow=j.workflow, cadence=Cadence(j.cadence), interval_minutes=j.interval_minutes,
        hour_utc=j.hour_utc, weekday=j.weekday, day_of_month=j.day_of_month, params=j.params or {},
        failure_policy=FailurePolicy.model_validate(j.failure_policy or {}),
        budget=JobBudget.model_validate(j.budget or {}), status=JobStatus(j.status), next_run_at=j.next_run_at,
        last_run_at=j.last_run_at, last_status=RunStatus(j.last_status) if j.last_status else None,
        consecutive_failures=j.consecutive_failures, created_by=j.created_by, created_at=j.created_at)


def run_out(r: LearningJobRun) -> JobRunOut:
    return JobRunOut(id=r.id, job_id=r.job_id, job_name=r.job_name, status=RunStatus(r.status), task_id=r.task_id,
                     attempt=r.attempt, scheduled_for=r.scheduled_for, started_at=r.started_at,
                     finished_at=r.finished_at, cost_usd=r.cost_usd, result=r.result, error=r.error)


# ------------------------------------------------------------------ jobs
def get_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> LearningJob:
    j = db.execute(select(LearningJob).where(LearningJob.id == job_id, LearningJob.tenant_id == ctx.tenant_id,
                                             LearningJob.deleted_at.is_(None))).scalar_one_or_none()
    if j is None:
        raise NotFound("Job not found")
    return j


def _validate_schedule(cadence: str, interval_minutes: int | None) -> None:
    if cadence == Cadence.interval.value and not interval_minutes:
        raise ValidationFailed("interval cadence requires interval_minutes", details={"field": "interval_minutes"})


def _compute_next(j: LearningJob, now: datetime) -> datetime | None:
    return next_run_after(j.cadence, now, interval_minutes=j.interval_minutes, hour_utc=j.hour_utc,
                          weekday=j.weekday, day_of_month=j.day_of_month)


def _audit(db: Session, ctx: AuthContext, action: str, j: LearningJob, outcome: str = "success",
           **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="learning_job", resource_id=j.id, outcome=outcome,
                 details={"workflow": j.workflow, "name": j.name, **details})


def _require_submit_rights(ctx: AuthContext, task_kind: str) -> None:
    """Jobs execute with the creator's identity, so the creator must be able to submit that task kind themselves."""
    if not ctx.can("tasks:create"):
        raise Forbidden("Creating or running a learning job requires tasks:create", code="permission_denied",
                        details={"missing": ["tasks:create"]})
    try:
        from ..tasks import kinds
        k = kinds.get_kind(task_kind)
    except Exception:  # noqa: BLE001
        k = None
    perm = getattr(k, "required_permission", None)
    if perm and not ctx.can(perm):
        raise Forbidden(f"Task kind '{task_kind}' requires {perm}", code="permission_denied",
                        details={"missing": [perm]})


def create_job(db: Session, ctx: AuthContext, body: JobCreate) -> JobOut:
    try:
        task_kind, defaults = workflows.resolve(body.workflow)
    except KeyError:
        raise ValidationFailed("Unknown workflow (not a workflow key nor a registered task kind)",
                               details={"field": "workflow", "known": sorted(workflows.specs())}) from None
    _validate_schedule(body.cadence.value, body.interval_minutes)
    if not workflows.kind_registered(task_kind):  # would only fail at run time and then auto-pause
        raise Unavailable(f"Workflow '{body.workflow}' is unavailable: task kind '{task_kind}' is not registered",
                          details={"workflow": body.workflow, "task_kind": task_kind})
    _require_submit_rights(ctx, task_kind)
    now = utcnow()
    j = LearningJob(
        tenant_id=ctx.tenant_id, name=body.name, workflow=body.workflow, task_kind=task_kind,
        cadence=body.cadence.value, interval_minutes=body.interval_minutes, hour_utc=body.hour_utc,
        weekday=body.weekday, day_of_month=body.day_of_month, params={**defaults, **body.params},
        failure_policy=body.failure_policy.model_dump(), budget=body.budget.model_dump(),
        status=JobStatus.active.value if body.enabled else JobStatus.disabled.value, created_by=ctx.user_id,
        owner={"email": ctx.email, "roles": list(ctx.roles), "permissions": sorted(ctx.permissions)})
    j.next_run_at = _compute_next(j, now) if body.enabled else None
    db.add(j)
    db.flush()
    _audit(db, ctx, "learning.job.create", j, cadence=j.cadence)
    return job_out(j)


def update_job(db: Session, ctx: AuthContext, job_id: uuid.UUID, body: JobUpdate) -> JobOut:
    j = get_job(db, ctx, job_id)
    changes = body.model_dump(exclude_unset=True)
    for f in ("name", "cadence", "interval_minutes", "hour_utc", "weekday", "day_of_month"):
        if f in changes and changes[f] is not None:
            setattr(j, f, changes[f].value if f == "cadence" else changes[f])
    if "params" in changes and changes["params"] is not None:
        j.params = changes["params"]
    if body.failure_policy is not None:
        j.failure_policy = body.failure_policy.model_dump()
    if body.budget is not None:
        j.budget = body.budget.model_dump()
    _validate_schedule(j.cadence, j.interval_minutes)
    if j.status == JobStatus.active.value:
        j.next_run_at = _compute_next(j, utcnow())
    db.flush()
    _audit(db, ctx, "learning.job.update", j, fields=sorted(changes))
    return job_out(j)


def delete_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> None:
    """Soft delete: the job stops being scheduled and listed; its run history stays (job_name is denormalised)."""
    j = get_job(db, ctx, job_id)
    j.deleted_at, j.status, j.next_run_at = utcnow(), JobStatus.disabled.value, None
    _cancel_scheduled(db, j, "job deleted")
    db.flush()
    _audit(db, ctx, "learning.job.delete", j)


def _cancel_scheduled(db: Session, j: LearningJob, why: str) -> int:
    """Cancel runs not yet dispatched (incl. pending retries) so a paused/deleted job never executes them."""
    n = 0
    for r in db.execute(select(LearningJobRun).where(LearningJobRun.job_id == j.id,
                                                     LearningJobRun.status == RunStatus.scheduled.value,
                                                     LearningJobRun.tenant_id == j.tenant_id)).scalars():
        r.status, r.finished_at, r.error = RunStatus.cancelled.value, utcnow(), why
        n += 1
    return n


def pause_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> JobOut:
    j = get_job(db, ctx, job_id)
    j.status, j.next_run_at = JobStatus.paused.value, None
    cancelled = _cancel_scheduled(db, j, "job paused")
    db.flush()
    _audit(db, ctx, "learning.job.pause", j, cancelled_runs=cancelled)
    return job_out(j)


def resume_job(db: Session, ctx: AuthContext, job_id: uuid.UUID) -> JobOut:
    j = get_job(db, ctx, job_id)
    j.status = JobStatus.active.value
    j.consecutive_failures = 0
    j.next_run_at = _compute_next(j, utcnow())
    db.flush()
    _audit(db, ctx, "learning.job.resume", j)
    return job_out(j)


# ------------------------------------------------------------------ owner identity
def owner_ctx(db: Session, j: LearningJob) -> AuthContext | None:
    """Execution identity of a scheduled run: the creator's snapshot, intersected with their CURRENT role permissions;
    None when the account/tenant is no longer active."""
    snap = j.owner or {}
    perms = frozenset(snap.get("permissions", []))
    roles = list(snap.get("roles", []))
    try:
        from ..core_auth.models import Tenant, User
        from ..core_auth.service import permissions_of
        user = db.execute(select(User).where(User.id == j.created_by, User.tenant_id == j.tenant_id)).scalar_one_or_none()
        tenant = db.get(Tenant, j.tenant_id)
        if user is not None:
            if not user.is_active or (tenant is not None and not tenant.is_active):
                return None
            current = permissions_of(db, j.tenant_id, list(user.roles))
            roles = list(user.roles)
            if "*" not in current:
                perms = frozenset(p for p in perms if p in current)
    except ModuleNotFoundError:
        pass
    return AuthContext(user_id=j.created_by, tenant_id=j.tenant_id, email=snap.get("email", ""), roles=roles,
                       permissions=perms)


# ------------------------------------------------------------------ runs
def new_run(db: Session, j: LearningJob, *, scheduled_for: datetime, trigger: str, attempt: int = 1,
            requested_by: uuid.UUID | None = None) -> LearningJobRun:
    r = LearningJobRun(tenant_id=j.tenant_id, job_id=j.id, job_name=j.name, status=RunStatus.scheduled.value,
                       trigger=trigger, attempt=attempt, scheduled_for=scheduled_for, requested_by=requested_by)
    db.add(r)
    db.flush()
    return r


def _finish(r: LearningJobRun, status: RunStatus, error: str | None = None) -> None:
    r.status, r.error, r.finished_at = status.value, error[:2000] if error else None, utcnow()


def _runs_today(db: Session, j: LearningJob, now: datetime, exclude: uuid.UUID) -> int:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return db.execute(select(func.count()).select_from(LearningJobRun).where(
        LearningJobRun.job_id == j.id, LearningJobRun.tenant_id == j.tenant_id, LearningJobRun.id != exclude,
        LearningJobRun.task_id.is_not(None), LearningJobRun.created_at >= start)).scalar_one()


def _budget_block(db: Session, j: LearningJob, r: LearningJobRun, ctx: AuthContext, now: datetime) -> str | None:
    cap = (j.budget or {}).get("max_runs_per_day")
    if cap is not None and _runs_today(db, j, now, r.id) >= cap:
        return f"max_runs_per_day={cap} reached for this job"
    try:
        from ..budgets import service as budgets
    except ModuleNotFoundError:
        return None
    out = budgets.evaluate(db, ctx)
    return None if out.allowed else "tenant budget exhausted: " + "; ".join(out.warnings)


def dispatch(db: Session, j: LearningJob, r: LearningJobRun, engine: Any, *, ctx: AuthContext | None = None) -> None:
    """Submit one `scheduled` run through the task engine. Never raises for expected refusals; records them."""
    from ..tasks import gates
    from ..tasks import service as tasks_service

    now = utcnow()
    claimed = cast("CursorResult[Any]", db.execute(update(LearningJobRun).where(
        LearningJobRun.id == r.id, LearningJobRun.tenant_id == r.tenant_id,
        LearningJobRun.status == RunStatus.scheduled.value)
        .values(status=RunStatus.running.value, started_at=now).execution_options(synchronize_session=False)))
    if claimed.rowcount != 1:
        return  # another scheduler instance owns it
    db.commit()
    db.refresh(r)
    ctx = ctx or owner_ctx(db, j)
    if ctx is None:
        _finish(r, RunStatus.failed, "job owner account is inactive")
        return _after_final(db, j, r)
    if gates.is_stopped(db, ctx):
        _finish(r, RunStatus.skipped_stopped, "STOP is engaged")
        return _after_final(db, j, r)
    block = _budget_block(db, j, r, ctx, now)
    if block:
        _finish(r, RunStatus.skipped_budget, block)
        return _after_final(db, j, r)
    if not ctx.can("tasks:create"):
        _finish(r, RunStatus.failed, "job owner no longer holds tasks:create")
        return _after_final(db, j, r)
    jb = j.budget or {}
    envelope = {k: v for k, v in (("max_cost_usd", jb.get("max_cost_usd_per_run")),
                                  ("max_tokens", jb.get("max_tokens_per_run"))) if v is not None}
    try:
        task = tasks_service.submit(db, ctx, TaskCreate.model_validate({
            "kind": j.task_kind, "title": f"[learning] {j.name}"[:200], "input": dict(j.params or {}),
            "budget": envelope or None}), engine)
    except SystemStopped as exc:
        db.rollback()
        _finish(r, RunStatus.skipped_stopped, str(exc))
    except BudgetExceeded as exc:
        db.rollback()
        _finish(r, RunStatus.skipped_budget, str(exc))
    except AppError as exc:
        db.rollback()
        _finish(r, RunStatus.failed, f"{exc.code}: {exc}")
    else:
        r.task_id = task.id
        audit.record(db, ctx, "learning.job.run", resource_type="learning_job", resource_id=j.id,
                     details={"run_id": str(r.id), "task_id": str(task.id), "trigger": r.trigger,
                              "attempt": r.attempt})
        db.flush()
        return
    _after_final(db, j, r)


def _after_final(db: Session, j: LearningJob, r: LearningJobRun) -> None:
    """Book-keeping once a run is terminal: job last_* fields, retries, consecutive failures, auto-pause."""
    now = utcnow()
    j.last_run_at, j.last_status = r.finished_at or now, r.status
    if r.status == RunStatus.succeeded.value:
        j.consecutive_failures = 0
    elif r.status == RunStatus.failed.value:
        fp = FailurePolicy.model_validate(j.failure_policy or {})
        if r.attempt <= fp.max_retries and j.deleted_at is None:
            delay = fp.backoff_seconds * (2 ** (r.attempt - 1))
            new_run(db, j, scheduled_for=now + timedelta(seconds=delay), trigger="retry", attempt=r.attempt + 1,
                    requested_by=r.requested_by)
        else:
            j.consecutive_failures += 1
            if j.consecutive_failures >= fp.pause_after_consecutive_failures and j.status == JobStatus.active.value:
                j.status, j.next_run_at = JobStatus.paused.value, None
                audit.record(db, None, "learning.job.auto_pause", resource_type="learning_job", resource_id=j.id,
                             tenant_id=j.tenant_id, actor_id=j.created_by, outcome="denied",
                             details={"consecutive_failures": j.consecutive_failures})
    db.flush()


def _metered_cost(db: Session, tenant_id: uuid.UUID, task_id: uuid.UUID) -> float | None:
    try:
        from ..budgets.models import UsageRecord
    except ModuleNotFoundError:
        return None
    row = db.execute(select(func.sum(UsageRecord.cost_usd), func.count()).where(
        UsageRecord.task_id == task_id, UsageRecord.tenant_id == tenant_id)).one()
    return float(row[0]) if row[1] else None


def reconcile_run(db: Session, r: LearningJobRun, now: datetime | None = None) -> bool:
    """Mirror the state of the run's task into the run row. Returns True when the run became terminal."""
    from ..tasks.models import TasksTask

    now = now or utcnow()
    if r.status != RunStatus.running.value:
        return False
    j = db.get(LearningJob, r.job_id)
    if r.task_id is None:
        if r.started_at and now - r.started_at > DISPATCH_GRACE:
            _finish(r, RunStatus.failed, "dispatch was interrupted before a task was created")
            if j is not None:
                _after_final(db, j, r)
            return True
        return False
    t = db.execute(select(TasksTask).where(TasksTask.id == r.task_id, TasksTask.tenant_id == r.tenant_id)).scalar_one_or_none()
    if t is None:
        _finish(r, RunStatus.failed, "task record is missing")
    elif t.status == "succeeded":
        r.status, r.result, r.finished_at = RunStatus.succeeded.value, t.result, t.finished_at or now
        r.cost_usd = _metered_cost(db, r.tenant_id, t.id)
    elif t.status == "failed":
        r.status, r.error, r.finished_at = RunStatus.failed.value, (t.error or "task failed")[:2000], t.finished_at or now
        r.cost_usd = _metered_cost(db, r.tenant_id, t.id)
    elif t.status == "cancelled":
        r.status, r.finished_at, r.error = RunStatus.cancelled.value, t.finished_at or now, t.error
    elif t.status == "interrupted":  # process died mid-run: the run ends as failed so the retry policy applies
        _finish(r, RunStatus.failed, "task was interrupted (process restart); the retry policy applies")
    elif t.status == "paused":  # STOP / manual pause: not a failure, the next window starts a fresh run
        _finish(r, RunStatus.skipped_stopped, "task was paused (STOP engaged or manual pause)")
    else:
        if t.started_at and r.started_at != t.started_at:
            r.started_at = t.started_at
        return False
    if j is not None:
        _after_final(db, j, r)
    db.flush()
    return True


def reconcile_tenant(db: Session, tenant_id: uuid.UUID) -> int:
    rows = list(db.execute(select(LearningJobRun).where(LearningJobRun.tenant_id == tenant_id,
                                                        LearningJobRun.status == RunStatus.running.value)).scalars())
    return sum(1 for r in rows if reconcile_run(db, r))


def run_now(db: Session, ctx: AuthContext, job_id: uuid.UUID, engine: Any) -> JobRunOut:
    j = get_job(db, ctx, job_id)
    if j.status == JobStatus.disabled.value:
        raise ValidationFailed("Job is disabled; resume it first", details={"status": j.status})
    _require_submit_rights(ctx, j.task_kind)
    r = new_run(db, j, scheduled_for=utcnow(), trigger="manual", requested_by=ctx.user_id)
    audit.record(db, ctx, "learning.job.run_now", resource_type="learning_job", resource_id=j.id,
                 details={"run_id": str(r.id)})
    db.commit()
    dispatch(db, j, r, engine, ctx=ctx)  # runs as the requester (never broader than the caller's own rights)
    db.commit()
    db.refresh(r)
    return run_out(r)


def due_work(db: Session, now: datetime) -> tuple[list[LearningJob], list[LearningJobRun]]:
    jobs = list(db.execute(select(LearningJob).where(
        LearningJob.status == JobStatus.active.value, LearningJob.deleted_at.is_(None),
        LearningJob.next_run_at.is_not(None), LearningJob.next_run_at <= now)).scalars())
    runs = list(db.execute(select(LearningJobRun).where(
        LearningJobRun.status == RunStatus.scheduled.value, LearningJobRun.scheduled_for <= now)).scalars())
    return jobs, runs


def trigger_due_job(db: Session, j: LearningJob, now: datetime) -> LearningJobRun | None:
    """Claim a due job (compare-and-set on next_run_at so two schedulers never double-fire), create its run."""
    old = j.next_run_at
    nxt = _compute_next(j, now)
    res = cast("CursorResult[Any]", db.execute(update(LearningJob).where(LearningJob.id == j.id, LearningJob.tenant_id == j.tenant_id,
                                               LearningJob.next_run_at == old)
                     .values(next_run_at=nxt).execution_options(synchronize_session=False)))
    if res.rowcount != 1:
        return None
    db.refresh(j)
    busy = db.execute(select(func.count()).select_from(LearningJobRun).where(
        LearningJobRun.job_id == j.id, LearningJobRun.tenant_id == j.tenant_id,
        LearningJobRun.status.in_(IN_FLIGHT))).scalar_one()
    if busy:
        return None  # previous run still in flight: this window coalesces into the next one (no overlap)
    return new_run(db, j, scheduled_for=old or now, trigger="schedule")


def counts(db: Session, tenant_id: uuid.UUID, now: datetime) -> tuple[int, int, int]:
    base = (LearningJob.tenant_id == tenant_id, LearningJob.deleted_at.is_(None))
    total = db.execute(select(func.count()).select_from(LearningJob).where(*base)).scalar_one()
    active = db.execute(select(func.count()).select_from(LearningJob).where(
        *base, LearningJob.status == JobStatus.active.value)).scalar_one()
    due = db.execute(select(func.count()).select_from(LearningJob).where(
        *base, LearningJob.status == JobStatus.active.value, LearningJob.next_run_at.is_not(None),
        LearningJob.next_run_at <= now)).scalar_one()
    return total, active, due
