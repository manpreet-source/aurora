"""agent_graph persistence, access and lifecycle glue. The task engine owns the lifecycle; this module only mirrors it
into `agent_graph_workflow` (so the UI can show phase/plan/checkpoints) and never moves a task by itself."""

from __future__ import annotations

import contextlib
import hashlib
import json
import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.agent_graph import (
    WORKFLOW_TASK_KIND,
    CheckpointOut,
    WorkflowCreate,
    WorkflowOut,
    WorkflowPhase,
    WorkflowResumeIn,
    WorkflowStatus,
)
from ..contracts.agent_roster import ROSTER_KEYS
from ..contracts.budgets import BudgetEnvelope
from ..contracts.common import AuthContext
from ..contracts.protocols import SERVICE_AGENT_RUNTIME
from ..contracts.tasks import TaskCreate, TaskStatus
from ..errors import AppError, Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from ..tasks import service as tasks
from .models import AgentGraphCheckpoint, AgentGraphWorkflow

if TYPE_CHECKING:
    from ..contracts.tasks import WorkflowEngine

# `task.run.*` falls back to the seeded require_approval policy (task-run-other); `agents.*` is allow-listed, so the
# human interrupt uses a task.run action OUTSIDE `task.run.agent.*`. A dedicated locked policy is a recommended
# follow-up (docs limitation), the behaviour is the same.
ACTION_APPROVE_PLAN = "task.run.workflow_gate.plan_approval"
ACTION_START = "agents.workflow.start"
RESERVED_AGENTS = frozenset({"supervisor"})
DEFAULT_WORKERS: tuple[str, ...] = tuple(k for k in ROSTER_KEYS if k not in {"supervisor", "planning", "evaluation"})
TERMINAL = frozenset({WorkflowStatus.succeeded, WorkflowStatus.failed, WorkflowStatus.cancelled,
                      WorkflowStatus.limit_exceeded})


# ------------------------------------------------------------------ mapping / access
def to_out(w: AgentGraphWorkflow) -> WorkflowOut:
    return WorkflowOut(
        id=w.id, run_id=w.id, task_id=w.task_id or uuid.UUID(int=0), goal=w.goal, status=WorkflowStatus(w.status),
        phase=WorkflowPhase(w.phase), step_count=w.step_count, max_steps=w.max_steps, plan=w.plan, result=w.result,
        pending_approval_id=w.pending_approval_id, simulated=w.simulated, checkpoint_count=w.checkpoint_count,
        created_by=w.created_by, created_at=w.created_at, finished_at=w.finished_at)


def checkpoint_out(c: AgentGraphCheckpoint) -> CheckpointOut:
    return CheckpointOut(id=c.id, workflow_id=c.workflow_id, seq=c.seq, phase=WorkflowPhase(c.phase), node=c.node,
                         state_summary=c.state_summary or {}, created_at=c.created_at)


def _get(db: Session, ctx: AuthContext, workflow_id: uuid.UUID) -> AgentGraphWorkflow:
    w = db.execute(select(AgentGraphWorkflow).where(AgentGraphWorkflow.id == workflow_id,
                                                    AgentGraphWorkflow.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if w is None or not (ctx.is_service or w.created_by == ctx.user_id or ctx.can("agents:manage")):
        raise NotFound("Workflow not found")
    return w


def _sync_from_task(db: Session, ctx: AuthContext, w: AgentGraphWorkflow) -> None:
    """The engine can end a task without the handler getting to write (deadline, owner deactivated, crash): reconcile
    a non-terminal workflow with its task so the two never disagree about a finished run."""
    if w.task_id is None or WorkflowStatus(w.status) in TERMINAL:
        return
    try:
        t = tasks.get_task(db, ctx, w.task_id)
    except NotFound:
        return
    mapped = {TaskStatus.failed: WorkflowStatus.failed, TaskStatus.cancelled: WorkflowStatus.cancelled}.get(
        TaskStatus(t.status))
    if mapped is not None:
        w.status, w.error, w.finished_at = mapped.value, (t.error or w.error), t.finished_at or utcnow()
        db.flush()


def get_workflow(db: Session, ctx: AuthContext, workflow_id: uuid.UUID) -> WorkflowOut:
    w = _get(db, ctx, workflow_id)
    _sync_from_task(db, ctx, w)
    return to_out(w)


def list_workflows(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                   status: WorkflowStatus | None) -> tuple[list[WorkflowOut], str | None]:
    stmt = select(AgentGraphWorkflow).where(AgentGraphWorkflow.tenant_id == ctx.tenant_id)
    if not (ctx.is_service or ctx.can("agents:manage")):
        stmt = stmt.where(AgentGraphWorkflow.created_by == ctx.user_id)
    if status is not None:
        stmt = stmt.where(AgentGraphWorkflow.status == status.value)
    rows, nxt = paginate(db, stmt, AgentGraphWorkflow, limit=limit, cursor=cursor)
    for r in rows:
        _sync_from_task(db, ctx, r)
    return [to_out(r) for r in rows], nxt


def list_checkpoints(db: Session, ctx: AuthContext, workflow_id: uuid.UUID) -> list[CheckpointOut]:
    _get(db, ctx, workflow_id)
    rows = db.execute(select(AgentGraphCheckpoint).where(
        AgentGraphCheckpoint.tenant_id == ctx.tenant_id, AgentGraphCheckpoint.workflow_id == workflow_id)
        .order_by(AgentGraphCheckpoint.seq)).scalars().all()
    return [checkpoint_out(c) for c in rows]


# ------------------------------------------------------------------ agent_messages run (workflow id == run id)
def open_run(db: Session, ctx: AuthContext, w: AgentGraphWorkflow) -> bool:
    """Create the agent_messages run that carries the workflow's id (contract: workflow id == run id). Best effort and
    honest: when agent_messages / the agent directory is unavailable the workflow still runs, untracked there."""
    from ..agent_messages import service as messages

    try:
        messages.get_run(db, ctx, w.id)
        return True  # already opened (resume / retry)
    except NotFound:
        pass
    try:
        messages.create_run(db, ctx, goal=w.goal, entry_agent="supervisor", workflow_id=w.id, task_id=w.task_id,
                            run_id=w.id)
    except AppError:  # unavailable directory, unseeded/disabled supervisor
        return False
    return True


def close_run(db: Session, ctx: AuthContext, workflow_id: uuid.UUID, status: WorkflowStatus, error: str | None = None,
              simulated: bool = False) -> None:
    """Mirror the workflow's terminal state onto its agent_messages run (no-op when there is none)."""
    from ..agent_messages import service as messages
    from ..contracts.agent_messages import RunStatus

    mapped = {WorkflowStatus.succeeded: RunStatus.succeeded, WorkflowStatus.cancelled: RunStatus.cancelled,
              WorkflowStatus.limit_exceeded: RunStatus.limit_exceeded}.get(status, RunStatus.failed)
    with contextlib.suppress(AppError):  # no such run (untracked) or already terminal
        messages.finish_run(db, ctx, workflow_id, mapped, error=error, simulated=simulated)


# ------------------------------------------------------------------ routes' lifecycle operations
def create(db: Session, ctx: AuthContext, body: WorkflowCreate, engine: WorkflowEngine | None) -> WorkflowOut:
    if registry.get_service(SERVICE_AGENT_RUNTIME) is None:
        raise Unavailable("The agent runtime is not available; workflows cannot run", code="unavailable")
    agents = list(dict.fromkeys(body.agents)) or list(DEFAULT_WORKERS)
    bad = [a for a in agents if a not in ROSTER_KEYS or a in RESERVED_AGENTS]
    if bad:
        raise ValidationFailed("Unknown or reserved worker agent keys", details={"agents": bad})
    wid = uuid.uuid4()
    security.require_allowed(db, ctx, ACTION_START, str(wid), {"goal_sha256": hashlib.sha256(
        body.goal.encode()).hexdigest()})
    lim = body.limits
    w = AgentGraphWorkflow(
        id=wid, tenant_id=ctx.tenant_id, created_by=ctx.user_id, goal=body.goal, status=WorkflowStatus.queued.value,
        phase=WorkflowPhase.plan.value, max_steps=lim.max_steps,
        config={"agents": agents, "limits": lim.model_dump(), "require_plan_approval": body.require_plan_approval,
                "model_id": str(body.model_id) if body.model_id else None, "input": body.input})
    db.add(w)
    db.flush()
    audit.record(db, ctx, "agents.workflow.create", resource_type="agent_workflow", resource_id=wid,
                 details={"max_steps": lim.max_steps, "agents": agents,
                          "require_plan_approval": body.require_plan_approval})
    task = tasks.submit(db, ctx, TaskCreate(
        kind=WORKFLOW_TASK_KIND, title=body.goal[:80], input={"workflow_id": str(wid)},
        budget=BudgetEnvelope(max_seconds=lim.max_seconds * 1.5 + 10)), engine)  # safety net above the graph's own cap
    db.execute(update(AgentGraphWorkflow).where(AgentGraphWorkflow.id == wid, AgentGraphWorkflow.task_id.is_(None))
               .values(task_id=task.id).execution_options(synchronize_session=False))
    db.commit()
    db.expire_all()
    return to_out(_get(db, ctx, wid))


def resume(db: Session, ctx: AuthContext, workflow_id: uuid.UUID, body: WorkflowResumeIn,
           engine: WorkflowEngine | None) -> WorkflowOut:
    w = _get(db, ctx, workflow_id)
    if WorkflowStatus(w.status) != WorkflowStatus.waiting_approval or w.pending_approval_id is None:
        raise Conflict("Workflow is not waiting for approval", details={"status": w.status})
    if body.approval_id != w.pending_approval_id:
        raise Forbidden("Approval is not the one bound to this workflow interrupt", code="forbidden")
    a = security.get_approval(db, ctx, body.approval_id)
    if a.action != ACTION_APPROVE_PLAN or a.resource != str(w.id):
        raise Forbidden("Approval is bound to a different action or workflow", code="forbidden")
    if a.status != "approved":
        raise Conflict(f"Approval is {a.status}, not approved", details={"status": a.status})
    if a.decided_by is not None and a.decided_by == a.requested_by:
        raise Forbidden("A workflow plan cannot be approved by the user who started it", code="forbidden")
    if w.task_id is None:
        raise Conflict("Workflow has no task yet")
    audit.record(db, ctx, "agents.workflow.resume", resource_type="agent_workflow", resource_id=w.id,
                 details={"approval_id": str(a.id)})
    w.status = WorkflowStatus.running.value
    db.commit()
    try:
        tasks.resume(db, ctx, w.task_id, engine)
    except Exception:
        db.rollback()
        w = _get(db, ctx, workflow_id)
        w.status = WorkflowStatus.waiting_approval.value
        db.commit()
        raise
    db.expire_all()
    return to_out(_get(db, ctx, workflow_id))


def cancel(db: Session, ctx: AuthContext, workflow_id: uuid.UUID, engine: WorkflowEngine | None) -> WorkflowOut:
    w = _get(db, ctx, workflow_id)
    if WorkflowStatus(w.status) in TERMINAL:
        raise Conflict(f"Workflow already {w.status}", details={"status": w.status})
    audit.record(db, ctx, "agents.workflow.cancel", resource_type="agent_workflow", resource_id=w.id)
    db.commit()
    if w.task_id is not None:
        t = tasks.cancel(db, ctx, w.task_id, engine)  # engine cancels a running handler cooperatively
        if TaskStatus(t.status) == TaskStatus.cancelled:  # not running: no handler will write the final state
            w = _get(db, ctx, workflow_id)
            w.status, w.finished_at = WorkflowStatus.cancelled.value, utcnow()
            w.pending_approval_id = None
            close_run(db, ctx, workflow_id, WorkflowStatus.cancelled)
            db.commit()
    else:  # task row not linked yet (create in flight): mark it and let the handler observe it
        w.status, w.finished_at = WorkflowStatus.cancelled.value, utcnow()
        close_run(db, ctx, workflow_id, WorkflowStatus.cancelled)
        db.commit()
    db.expire_all()
    return to_out(_get(db, ctx, workflow_id))


def plan_fingerprint(plan: list[dict[str, Any]] | None) -> str:
    return hashlib.sha256(json.dumps(plan or [], sort_keys=True, default=str).encode()).hexdigest()
