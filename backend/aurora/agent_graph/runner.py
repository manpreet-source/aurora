"""Task handler for kind `agent.workflow`: binds the LangGraph graph to the task engine, the agent runtime
(registry service `agent_runtime`), the security gates and DB checkpoints."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update

from .. import registry
from ..clock import utcnow
from ..contracts.agent_graph import WorkflowPhase, WorkflowStatus
from ..contracts.agent_roster import InvokeOut
from ..contracts.intelligence import Cancelled, ExecutionContext
from ..contracts.protocols import SERVICE_AGENT_RUNTIME
from ..contracts.security import StopScope
from ..contracts.taskkinds import TaskEmitterLike
from ..contracts.tasks import TaskContext
from ..errors import AppError, ApprovalRequired, Conflict, Forbidden, NotFound, SystemStopped, Unavailable
from ..security import service as security
from .graph import GraphDeps, GraphState, run_graph
from .models import AgentGraphCheckpoint, AgentGraphWorkflow
from .service import ACTION_APPROVE_PLAN, TERMINAL, close_run, open_run, plan_fingerprint

NODE_ORDER = ("plan", "approve", "delegate", "collect", "evaluate", "synthesize")


class WorkflowTaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_id: uuid.UUID


def _initial_state(w: AgentGraphWorkflow) -> GraphState:
    cfg, lim = w.config, w.config["limits"]
    return {"goal": w.goal, "agents": list(cfg["agents"]), "max_steps": lim["max_steps"],
            "max_tool_calls": lim["max_tool_calls"], "max_seconds": lim["max_seconds"],
            "require_plan_approval": bool(cfg["require_plan_approval"]), "plan_approved": False, "plan": [],
            "results": {}, "pending": [], "retries": 0, "step_count": 0, "tool_calls": 0, "elapsed": 0.0,
            "simulated": False, "next": "plan", "phase": "plan", "final_status": "", "error": None, "limit": None}


def _summary(s: GraphState) -> dict[str, Any]:
    return {"next": s.get("next"), "phase": s.get("phase"), "step_count": s.get("step_count", 0),
            "tool_calls": s.get("tool_calls", 0), "plan_steps": len(s.get("plan", [])),
            "results": {k: v.get("status") for k, v in s.get("results", {}).items()},
            "retries": s.get("retries", 0), "final_status": s.get("final_status") or None,
            "plan_source": s.get("plan_source")}


def _mark(emit: TaskEmitterLike, wid: uuid.UUID, **values: Any) -> None:
    with emit.session() as db:
        db.execute(update(AgentGraphWorkflow).where(AgentGraphWorkflow.id == wid).values(**values)
                   .execution_options(synchronize_session=False))


def _close(emit: TaskEmitterLike, auth: Any, wid: uuid.UUID, status: WorkflowStatus, error: str | None = None,
           simulated: bool = False) -> None:
    with emit.session() as db:
        close_run(db, auth, wid, status, error, simulated)


def run_workflow(ctx: ExecutionContext, task: TaskContext, raw: dict[str, Any], emit: TaskEmitterLike) -> dict[str, Any]:
    wid = WorkflowTaskIn.model_validate(raw).workflow_id
    auth = ctx.auth
    runtime = registry.get_service(SERVICE_AGENT_RUNTIME)
    with emit.session() as db:
        w = db.execute(select(AgentGraphWorkflow).where(
            AgentGraphWorkflow.id == wid, AgentGraphWorkflow.tenant_id == auth.tenant_id,
            AgentGraphWorkflow.created_by == auth.user_id)).scalar_one_or_none()
        if w is None:
            raise NotFound("Workflow not found for this task")
        if w.task_id not in (None, task.task_id):
            raise NotFound("Workflow belongs to a different task")
        if WorkflowStatus(w.status) in TERMINAL:  # a finished/cancelled workflow is never re-run
            if w.status != WorkflowStatus.succeeded.value:  # never report success for a workflow that did not
                raise Conflict(f"Workflow is already {w.status}; the task cannot succeed", details={"status": w.status})
            return {"workflow_id": str(wid), "status": w.status, "result": w.result, "simulated": w.simulated}
        if runtime is None:
            w.status, w.error, w.finished_at = WorkflowStatus.failed.value, "agent runtime unavailable", utcnow()
            raise Unavailable("The agent runtime is not available; workflow cannot run", code="unavailable")
        w.task_id, w.status = task.task_id, WorkflowStatus.running.value
        open_run(db, auth, w)  # the agent_messages run whose id is the workflow id
        pending_aid = w.pending_approval_id
        w.pending_approval_id = None
        cp = db.execute(select(AgentGraphCheckpoint).where(
            AgentGraphCheckpoint.workflow_id == wid, AgentGraphCheckpoint.tenant_id == auth.tenant_id)
            .order_by(AgentGraphCheckpoint.seq.desc()).limit(1)).scalar_one_or_none()
        state: GraphState = dict(cp.state) if cp is not None else _initial_state(w)  # type: ignore[assignment]
        seq = w.checkpoint_count
        model_id = uuid.UUID(w.config["model_id"]) if w.config.get("model_id") else None
    started = time.monotonic()
    prior = float(state.get("elapsed", 0.0))
    counter = {"seq": seq}

    def guard() -> None:
        ctx.check()  # cancellation token + deadline
        with emit.session() as db:
            security.assert_not_stopped(db, auth, StopScope.tasks)

    def invoke(agent: str, text: str, context: dict[str, Any]) -> InvokeOut:
        with emit.session() as db:
            return runtime.invoke(db, auth, agent, text, context=context, model_id=model_id,  # type: ignore[union-attr]
                                  cancel=ctx.cancel)

    def checkpoint(node: str, st: GraphState) -> None:
        counter["seq"] += 1
        phase = st.get("phase") or WorkflowPhase.plan.value
        with emit.session() as db:
            db.add(AgentGraphCheckpoint(tenant_id=auth.tenant_id, workflow_id=wid, seq=counter["seq"], phase=phase,
                                        node=node, state_summary=_summary(st), state=dict(st)))
            db.execute(update(AgentGraphWorkflow).where(AgentGraphWorkflow.id == wid).values(
                phase=phase, step_count=st.get("step_count", 0), plan=st.get("plan") or None,
                simulated=bool(st.get("simulated")), checkpoint_count=counter["seq"], pending_approval_id=None,
                status=WorkflowStatus.running.value).execution_options(synchronize_session=False))
        idx = NODE_ORDER.index(node)
        emit.checkpoint({"workflow_id": str(wid), "seq": counter["seq"], "next": st.get("next")})
        emit.step(idx, node, "succeeded", f"step_count={st.get('step_count', 0)}")
        emit.progress(min(0.95, counter["seq"] / 10))

    def approve_plan(st: GraphState) -> None:
        resource = str(wid)
        if pending_aid is not None:  # requester != approver is enforced at the gate itself, not only by the route
            with emit.session() as db:
                a = security.get_approval(db, auth, pending_aid)
                if a.status == "approved" and a.decided_by is not None and a.decided_by == a.requested_by:
                    raise Forbidden("A workflow plan cannot be approved by the user who started it", code="forbidden")
        context = {"workflow_id": resource, "plan_sha256": plan_fingerprint(st.get("plan"))}
        try:
            with emit.session() as db:
                security.require_allowed(db, auth, ACTION_APPROVE_PLAN, resource, context)
        except ApprovalRequired as exc:
            aid = (exc.details or {}).get("approval_id")
            _mark(emit, wid, status=WorkflowStatus.waiting_approval.value, phase=WorkflowPhase.plan.value,
                  pending_approval_id=uuid.UUID(str(aid)) if aid else None)
            raise

    deps = GraphDeps(invoke=invoke, guard=guard, checkpoint=checkpoint, approve_plan=approve_plan,
                     elapsed=lambda: prior + (time.monotonic() - started))
    try:
        final = run_graph(deps, state)
    except Cancelled:
        reason = ctx.cancel.reason
        if reason == "system_stop":
            _mark(emit, wid, status=WorkflowStatus.queued.value)  # task is paused by the engine; resumable
        elif reason == "deadline":
            _mark(emit, wid, status=WorkflowStatus.failed.value, error="deadline exceeded", finished_at=utcnow())
            _close(emit, auth, wid, WorkflowStatus.failed, "deadline exceeded")
        elif reason == "shutdown":
            _mark(emit, wid, status=WorkflowStatus.queued.value)
        else:
            _mark(emit, wid, status=WorkflowStatus.cancelled.value, finished_at=utcnow(), pending_approval_id=None)
            _close(emit, auth, wid, WorkflowStatus.cancelled)
        raise
    except ApprovalRequired:
        raise  # approve_plan already recorded waiting_approval
    except SystemStopped:
        _mark(emit, wid, status=WorkflowStatus.queued.value)
        raise
    except Exception as exc:
        _mark(emit, wid, status=WorkflowStatus.failed.value, error=f"{type(exc).__name__}: {exc}"[:500],
              finished_at=utcnow())
        _close(emit, auth, wid, WorkflowStatus.failed, f"{type(exc).__name__}: {exc}"[:500])
        raise
    status = final.get("final_status") or WorkflowStatus.failed.value
    result = {"answer": final.get("answer"), "status": status, "plan": final.get("plan", []),
              "plan_source": final.get("plan_source"), "plan_note": final.get("plan_note"),
              "steps": final.get("results", {}), "evaluation": final.get("evaluation", {}),
              "limit": final.get("limit"), "error": final.get("error"), "step_count": final.get("step_count", 0),
              "tool_calls": final.get("tool_calls", 0), "simulated": bool(final.get("simulated")),
              "model_output_is_untrusted": True}
    _mark(emit, wid, status=status, phase=WorkflowPhase.done.value, result=result, error=final.get("error"),
          step_count=final.get("step_count", 0), simulated=bool(final.get("simulated")), finished_at=utcnow(),
          pending_approval_id=None)
    _close(emit, auth, wid, WorkflowStatus(status), final.get("error") or final.get("limit"),
           bool(final.get("simulated")))
    emit.progress(1.0)
    if status != WorkflowStatus.succeeded.value:  # one lifecycle: the task fails when the workflow did not succeed
        raise AppError(f"Workflow ended {status}: {final.get('error') or final.get('limit') or 'no detail'}"[:500])
    return {"workflow_id": str(wid), "status": status, "result": result, "simulated": bool(final.get("simulated"))}
