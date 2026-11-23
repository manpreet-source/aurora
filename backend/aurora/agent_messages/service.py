"""Message bus, delegation graph (cycle-safe), run limits, failure isolation, conflict review.

Rules (enforced here, never by a model): content is untrusted DATA (scanned, never changes permissions); sender and
recipient must be known, enabled agents (or the reserved `supervisor`); `delegate` needs the sender's
`may_delegate_to`; delegation cycles / depth overruns are REJECTED and recorded; limits stop the run
(`limit_exceeded`); an agent failure becomes an `error` message and never raises out of `isolated`.
"""

from __future__ import annotations

import base64
import hashlib
import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import ensure_utc, utcnow
from ..contracts.agent_messages import (
    AgentMessage,
    AgentMessageOut,
    AgentRunOut,
    ConflictOut,
    ConflictResolveIn,
    ConflictStatus,
    DelegationEdge,
    DelegationGraphOut,
    MessageType,
    RunCounters,
    RunLimits,
    RunStatus,
    ValidateMessageOut,
)
from ..contracts.common import AuthContext
from ..errors import AppError, Conflict, NotFound, ValidationFailed
from ..ids import new_id
from ..pagination import paginate
from ..security import service as security_service
from . import seams
from .models import AgentConflictRow, AgentEdgeRow, AgentMessageRow, AgentRunRow

SUPERVISOR = "supervisor"
ACTIVE = frozenset({RunStatus.pending.value, RunStatus.running.value, RunStatus.waiting_approval.value})
BLOCKED_PLACEHOLDER = "[content withheld: blocked by injection scanner]"


class RunLimitExceeded(AppError):
    status_code, code = 409, "agent_limit_exceeded"


class RunNotActive(AppError):
    status_code, code = 409, "agent_run_not_active"


class DelegationRejected(AppError):
    status_code, code = 409, "delegation_rejected"


# ---- run helpers ---------------------------------------------------------------------------------------------
def _run_out(r: AgentRunRow) -> AgentRunOut:
    return AgentRunOut(
        id=r.id, goal=r.goal, entry_agent=r.entry_agent, status=RunStatus(r.status), limits=RunLimits(**r.limits),
        counters=RunCounters(steps=r.steps, tool_calls=r.tool_calls, messages=r.messages,
                             max_depth_seen=r.max_depth_seen, failures=r.failures),
        workflow_id=r.workflow_id, task_id=r.task_id, error=r.error, result=r.result, simulated=r.simulated,
        created_by=r.created_by, created_at=r.created_at, finished_at=r.finished_at)


def _can_see(ctx: AuthContext, created_by: uuid.UUID | None) -> bool:
    """Runs carry the creator's goal/outputs (possibly private memory evidence): creator or agents:manage only."""
    return ctx.is_service or created_by == ctx.user_id or ctx.can("agents:manage")


def _get_row(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunRow:
    row = db.execute(select(AgentRunRow).where(AgentRunRow.id == run_id, AgentRunRow.tenant_id == ctx.tenant_id)
                     ).scalar_one_or_none()
    if row is None or not _can_see(ctx, row.created_by):
        raise NotFound("Agent run not found")
    return row


def get_run(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunOut:
    return _run_out(_get_row(db, ctx, run_id))


def list_runs(db: Session, ctx: AuthContext, *, limit: int | None = None, cursor: str | None = None,
              status: str | None = None, agent: str | None = None) -> tuple[list[AgentRunOut], str | None]:
    stmt = select(AgentRunRow).where(AgentRunRow.tenant_id == ctx.tenant_id)
    if not (ctx.is_service or ctx.can("agents:manage")):
        stmt = stmt.where(AgentRunRow.created_by == ctx.user_id)
    if status:
        if status not in {s.value for s in RunStatus}:
            raise ValidationFailed("Unknown run status", details={"field": "status"})
        stmt = stmt.where(AgentRunRow.status == status)
    if agent:
        stmt = stmt.where(AgentRunRow.entry_agent == agent)
    rows, nxt = paginate(db, stmt, AgentRunRow, limit=limit, cursor=cursor)
    return [_run_out(r) for r in rows], nxt


def create_run(db: Session, ctx: AuthContext, *, goal: str, entry_agent: str, limits: RunLimits | None = None,
               workflow_id: uuid.UUID | None = None, task_id: uuid.UUID | None = None,
               simulated: bool = False, run_id: uuid.UUID | None = None) -> AgentRunOut:
    """`run_id` lets an orchestrator (agent_graph) use the workflow id as the run id (contract: workflow id == run id)."""
    agents = seams.lookup_agents(db, ctx)
    info = agents.get(entry_agent)
    if info is None or not info.enabled:
        raise ValidationFailed("Entry agent is unknown or disabled", details={"agent": entry_agent})
    row = AgentRunRow(id=run_id or new_id(), tenant_id=ctx.tenant_id, goal=goal[:4000], entry_agent=entry_agent,
                      status=RunStatus.running.value, limits=(limits or RunLimits()).model_dump(),
                      workflow_id=workflow_id, task_id=task_id, simulated=simulated, created_by=ctx.user_id)
    db.add(row)
    db.flush()
    audit.record(db, ctx, "agent_run.create", resource_type="agent_run", resource_id=row.id,
                 details={"entry_agent": entry_agent, "simulated": simulated})
    return _run_out(row)


def _terminate(db: Session, ctx: AuthContext, row: AgentRunRow, status: RunStatus, *, error: str | None = None,
               result: dict[str, Any] | None = None) -> None:
    if row.status not in ACTIVE:
        return
    row.status, row.error, row.finished_at = status.value, error, utcnow()
    if result is not None:
        row.result = result
    db.flush()
    audit.record(db, ctx, f"agent_run.{status.value}", resource_type="agent_run", resource_id=row.id,
                 outcome="success" if status in (RunStatus.succeeded, RunStatus.cancelled) else "failure",
                 details={"error": error} if error else {})


def finish_run(db: Session, ctx: AuthContext, run_id: uuid.UUID, status: RunStatus = RunStatus.succeeded, *,
               error: str | None = None, result: dict[str, Any] | None = None,
               simulated: bool | None = None) -> AgentRunOut:
    """`simulated=True` flags a run whose answers came from a stub/fallback provider (never cleared once set)."""
    if status.value in ACTIVE:
        raise ValidationFailed("finish_run needs a terminal status")
    row = _get_row(db, ctx, run_id)
    if simulated and not row.simulated:
        row.simulated = True
    _terminate(db, ctx, row, status, error=error, result=result)
    return _run_out(row)


def cancel_run(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunOut:
    row = _get_row(db, ctx, run_id)
    if row.status in ACTIVE:
        _terminate(db, ctx, row, RunStatus.cancelled)
        _add_message(db, ctx, row, AgentMessage(run_id=row.id, type=MessageType.control, sender=SUPERVISOR,
                                                recipient=SUPERVISOR, content="cancel"), scan=False)
    return _run_out(row)


def _limit_hit(db: Session, ctx: AuthContext, row: AgentRunRow, what: str) -> RunLimitExceeded:
    _terminate(db, ctx, row, RunStatus.limit_exceeded, error=f"limit exceeded: {what}")
    db.commit()  # persist the terminal state even though the caller will see an exception
    return RunLimitExceeded(f"Run limit exceeded: {what}", details={"limit": what, "run_id": str(row.id)})


def check_active(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunOut:
    """Cooperative checkpoint: raises when cancelled/finished or the wall-clock limit passed."""
    row = _get_row(db, ctx, run_id)
    _ensure_active(db, ctx, row)
    return _run_out(row)


def _ensure_active(db: Session, ctx: AuthContext, row: AgentRunRow) -> None:
    if row.status not in ACTIVE:
        raise RunNotActive(f"Run is {row.status}", details={"status": row.status})
    if (utcnow() - ensure_utc(row.created_at)).total_seconds() > float(row.limits.get("max_seconds", 300)):
        raise _limit_hit(db, ctx, row, "max_seconds")


def _bump(db: Session, row: AgentRunRow, column: str) -> int:
    col = getattr(AgentRunRow, column)
    db.execute(update(AgentRunRow).where(AgentRunRow.id == row.id).values({column: col + 1}))
    db.refresh(row)
    return int(getattr(row, column))


def record_step(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunOut:
    row = _get_row(db, ctx, run_id)
    _ensure_active(db, ctx, row)
    if row.steps + 1 > int(row.limits["max_steps"]):
        raise _limit_hit(db, ctx, row, "max_steps")
    _bump(db, row, "steps")
    return _run_out(row)


def record_tool_call(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> AgentRunOut:
    row = _get_row(db, ctx, run_id)
    _ensure_active(db, ctx, row)
    if row.tool_calls + 1 > int(row.limits["max_tool_calls"]):
        raise _limit_hit(db, ctx, row, "max_tool_calls")
    _bump(db, row, "tool_calls")
    return _run_out(row)


# ---- delegation graph ----------------------------------------------------------------------------------------
_LIVE_EDGE = ("delegated", "completed", "failed")


def _live_edges(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> list[AgentEdgeRow]:
    return list(db.execute(select(AgentEdgeRow).where(
        AgentEdgeRow.run_id == run_id, AgentEdgeRow.tenant_id == ctx.tenant_id,
        AgentEdgeRow.status.in_(_LIVE_EDGE))).scalars())


def would_cycle(edges: list[tuple[str, str]], src: str, dst: str) -> bool:
    """True when adding src->dst creates a cycle: self-loop or an existing path dst ~> src (iterative DFS)."""
    if src == dst:
        return True
    adj: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
    seen, stack = {dst}, [dst]
    while stack:
        n = stack.pop()
        if n == src:
            return True
        for m in adj[n]:
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return False


def _agent_depth(edges: list[AgentEdgeRow], agent: str) -> int:
    ds = [e.depth for e in edges if e.to_agent == agent]
    return max(ds) if ds else 0


def _delegation_problem(agents: dict[str, seams.AgentInfo], edges: list[AgentEdgeRow], limits: dict[str, Any],
                        src: str, dst: str) -> tuple[str, str] | None:
    """Return (edge_status, reason) when the delegation must be rejected."""
    info = agents.get(src)
    if src != SUPERVISOR and (info is None or dst not in info.may_delegate_to):
        return "rejected_scope", f"{src} may not delegate to {dst}"
    if would_cycle([(e.from_agent, e.to_agent) for e in edges], src, dst):
        return "rejected_cycle", f"delegation {src} -> {dst} would create a cycle"
    if _agent_depth(edges, src) + 1 > int(limits["max_depth"]):
        return "rejected_depth", f"delegation depth would exceed max_depth={limits['max_depth']}"
    return None


# ---- message envelope ----------------------------------------------------------------------------------------
def _envelope_errors(db: Session, ctx: AuthContext, msg: AgentMessage, row: AgentRunRow,
                     agents: dict[str, seams.AgentInfo], *, check_delegation: bool = True) -> list[str]:
    errs: list[str] = []
    for role, key in (("sender", msg.sender), ("recipient", msg.recipient)):
        if key == SUPERVISOR:
            continue
        info = agents.get(key)
        if info is None:
            errs.append(f"{role} '{key}' is not a known agent")
        elif not info.enabled:
            errs.append(f"{role} '{key}' is disabled")
    if msg.parent_message_id is not None:
        parent = db.execute(select(AgentMessageRow.run_id).where(
            AgentMessageRow.id == msg.parent_message_id, AgentMessageRow.tenant_id == ctx.tenant_id)).scalar_one_or_none()
        if parent != row.id:
            errs.append("parent_message_id does not belong to this run")
    if check_delegation and msg.type == MessageType.delegate and not errs:
        edges = _live_edges(db, ctx, row.id)
        prob = _delegation_problem(agents, edges, row.limits, msg.sender, msg.recipient)
        if prob:
            errs.append(prob[1])
    return errs


def validate_message(db: Session, ctx: AuthContext, msg: AgentMessage) -> ValidateMessageOut:
    """Dry-run: the same checks `send` performs, nothing persisted."""
    try:
        row = _get_row(db, ctx, msg.run_id)
    except NotFound:
        return ValidateMessageOut(valid=False, errors=["run not found"])
    errs: list[str] = []
    if row.status not in ACTIVE:
        errs.append(f"run is {row.status}")
    try:
        agents = seams.lookup_agents(db, ctx)
    except AppError as exc:
        return ValidateMessageOut(valid=False, errors=[*errs, exc.message])
    errs += _envelope_errors(db, ctx, msg, row, agents)
    if row.messages + 1 > int(row.limits["max_messages"]):
        errs.append("max_messages would be exceeded")
    return ValidateMessageOut(valid=not errs, errors=errs)


def _out(m: AgentMessageRow) -> AgentMessageOut:
    return AgentMessageOut(id=m.id, run_id=m.run_id, type=MessageType(m.type), sender=m.sender, recipient=m.recipient,
                           content=m.content, payload=m.payload, parent_message_id=m.parent_message_id, depth=m.depth,
                           created_at=m.created_at, scan_verdict=m.scan_verdict, untrusted=True)


def _add_message(db: Session, ctx: AuthContext, row: AgentRunRow, msg: AgentMessage, *, depth: int | None = None,
                 scan: bool = True) -> AgentMessageRow:
    mid = new_id()
    content, verdict = msg.content, None
    if scan and content:
        verdict = security_service.scan_text(db, ctx, content, source="agent_message", resource_ref=str(mid)).verdict.value
        if verdict == "blocked":
            content = BLOCKED_PLACEHOLDER
    seq = _bump(db, row, "messages")
    m = AgentMessageRow(id=mid, tenant_id=ctx.tenant_id, run_id=row.id, seq=seq, type=msg.type.value,
                        sender=msg.sender, recipient=msg.recipient, content=content, payload=msg.payload,
                        parent_message_id=msg.parent_message_id, depth=depth if depth is not None else 0,
                        scan_verdict=verdict)
    db.add(m)
    d = m.depth
    if d > row.max_depth_seen:
        row.max_depth_seen = d
    db.flush()
    return m


def send(db: Session, ctx: AuthContext, msg: AgentMessage) -> AgentMessageOut:
    """Validate and persist one message. Depth is computed server-side from the graph (client value ignored)."""
    row = _get_row(db, ctx, msg.run_id)
    _ensure_active(db, ctx, row)
    if row.messages + 1 > int(row.limits["max_messages"]):
        raise _limit_hit(db, ctx, row, "max_messages")
    agents = seams.lookup_agents(db, ctx)
    errs = _envelope_errors(db, ctx, msg, row, agents, check_delegation=False)
    if errs:
        raise ValidationFailed("Invalid agent message", details={"errors": errs})
    if msg.type == MessageType.delegate:
        edges = _live_edges(db, ctx, row.id)
        prob = _delegation_problem(agents, edges, row.limits, msg.sender, msg.recipient)
        depth = _agent_depth(edges, msg.sender) + 1
        if prob:
            db.add(AgentEdgeRow(id=new_id(), tenant_id=ctx.tenant_id, run_id=row.id, from_agent=msg.sender,
                                to_agent=msg.recipient, depth=depth, status=prob[0]))
            audit.record(db, ctx, "agent_run.delegation_rejected", resource_type="agent_run", resource_id=row.id,
                         outcome="denied", details={"from": msg.sender, "to": msg.recipient, "reason": prob[0]})
            db.commit()  # keep the rejected edge although the caller gets an error
            raise DelegationRejected(prob[1], details={"status": prob[0], "from": msg.sender, "to": msg.recipient})
        m = _add_message(db, ctx, row, msg, depth=depth)
        db.add(AgentEdgeRow(id=new_id(), tenant_id=ctx.tenant_id, run_id=row.id, from_agent=msg.sender,
                            to_agent=msg.recipient, depth=depth, message_id=m.id, status="delegated"))
        db.flush()
        return _out(m)
    edges = _live_edges(db, ctx, row.id)
    m = _add_message(db, ctx, row, msg, depth=_agent_depth(edges, msg.sender))
    if msg.type in (MessageType.result, MessageType.error):  # settle the delegation edge that targeted the sender
        status = "completed" if msg.type == MessageType.result else "failed"
        for e in edges:
            if e.to_agent == msg.sender and e.status == "delegated":
                e.status = status
        db.flush()
    return _out(m)


def list_messages(db: Session, ctx: AuthContext, run_id: uuid.UUID, *, limit: int | None = None,
                  cursor: str | None = None) -> tuple[list[AgentMessageOut], str | None]:
    _get_row(db, ctx, run_id)
    n = max(1, min(limit or 50, 200))
    after = 0
    if cursor:
        try:
            after = int(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode())
        except Exception as exc:  # noqa: BLE001
            raise ValidationFailed("Invalid pagination cursor", details={"field": "cursor"}) from exc
    rows = list(db.execute(select(AgentMessageRow).where(
        AgentMessageRow.run_id == run_id, AgentMessageRow.tenant_id == ctx.tenant_id, AgentMessageRow.seq > after)
        .order_by(AgentMessageRow.seq).limit(n + 1)).scalars())
    nxt = None
    if len(rows) > n:
        rows = rows[:n]
        nxt = base64.urlsafe_b64encode(str(rows[-1].seq).encode()).decode().rstrip("=")
    return [_out(m) for m in rows], nxt


def graph(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> DelegationGraphOut:
    row = _get_row(db, ctx, run_id)
    edges = list(db.execute(select(AgentEdgeRow).where(
        AgentEdgeRow.run_id == run_id, AgentEdgeRow.tenant_id == ctx.tenant_id)
        .order_by(AgentEdgeRow.created_at, AgentEdgeRow.id)).scalars())
    nodes = [row.entry_agent]
    for e in edges:
        for n in (e.from_agent, e.to_agent):
            if n not in nodes:
                nodes.append(n)
    return DelegationGraphOut(
        run_id=run_id, nodes=nodes, cycles_rejected=sum(e.status == "rejected_cycle" for e in edges),
        edges=[DelegationEdge(id=e.id, run_id=e.run_id, from_agent=e.from_agent, to_agent=e.to_agent, depth=e.depth,
                              message_id=e.message_id, status=e.status) for e in edges])


# ---- failure isolation ---------------------------------------------------------------------------------------
@dataclass
class IsolatedResult:
    ok: bool
    value: Any = None
    error: str | None = None
    message_id: uuid.UUID | None = None


def isolated(db: Session, ctx: AuthContext, run_id: uuid.UUID, agent: str, fn: Callable[[], Any]) -> IsolatedResult:
    """Run one agent step. Any failure becomes an `error` message to the supervisor plus a failure count; it never
    propagates. Run-level control exceptions (limit exceeded, run no longer active) DO propagate: they stop the run."""
    try:
        with db.begin_nested():
            value = fn()
        return IsolatedResult(True, value)
    except (RunLimitExceeded, RunNotActive):
        raise
    except Exception as exc:  # noqa: BLE001 - this is the isolation boundary
        text = f"{type(exc).__name__}: {exc}"[:2000]
        row = _get_row(db, ctx, run_id)
        _bump(db, row, "failures")
        mid: uuid.UUID | None = None
        if row.status in ACTIVE:
            m = _add_message(db, ctx, row, AgentMessage(run_id=run_id, type=MessageType.error, sender=agent,
                                                        recipient=SUPERVISOR, content=text,
                                                        payload={"exception": type(exc).__name__}),
                             depth=_agent_depth(_live_edges(db, ctx, run_id), agent))
            mid = m.id
            for e in _live_edges(db, ctx, run_id):
                if e.to_agent == agent and e.status == "delegated":
                    e.status = "failed"
        db.flush()
        return IsolatedResult(False, error=text, message_id=mid)


# ---- conflicting outputs -------------------------------------------------------------------------------------
def _conflict_out(c: AgentConflictRow) -> ConflictOut:
    return ConflictOut(id=c.id, run_id=c.run_id, topic=c.topic, agents=list(c.agents), outputs=list(c.outputs),
                       status=ConflictStatus(c.status), resolution=c.resolution, review_item_id=c.review_item_id,
                       created_at=c.created_at)


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def report_outputs(db: Session, ctx: AuthContext, run_id: uuid.UUID, topic: str,
                   outputs: list[tuple[str, str]]) -> ConflictOut | None:
    """outputs = [(agent, output_text)]. Distinct normalised outputs from different agents => a conflict item that
    is sent to the human review queue (collab) when available; otherwise it stays `open`. None when they agree."""
    row = _get_row(db, ctx, run_id)
    by_agent = {a: _norm(o) for a, o in outputs}
    if len(set(by_agent.values())) < 2:
        return None
    items = [{"agent": a, "output_hash": hashlib.sha256(_norm(o).encode()).hexdigest(),
              "summary": " ".join(o.split())[:240]} for a, o in outputs]
    c = AgentConflictRow(id=new_id(), tenant_id=ctx.tenant_id, run_id=row.id, topic=topic[:300],
                         agents=sorted(by_agent), outputs=items, status=ConflictStatus.open.value)
    db.add(c)
    db.flush()
    rid = seams.enqueue_review(db, ctx, ref_id=c.id, title=f"Agent conflict: {topic[:120]}",
                               detail={"run_id": str(row.id), "agents": c.agents})
    if rid is not None:
        c.review_item_id, c.status = rid, ConflictStatus.escalated.value
    _add_message(db, ctx, row, AgentMessage(run_id=row.id, type=MessageType.conflict, sender=SUPERVISOR,
                                            recipient=SUPERVISOR, content=f"conflict on: {topic[:200]}",
                                            payload={"conflict_id": str(c.id), "agents": c.agents}), scan=False)
    audit.record(db, ctx, "agent_run.conflict_detected", resource_type="agent_conflict", resource_id=c.id,
                 details={"run_id": str(row.id), "agents": c.agents, "escalated": rid is not None})
    return _conflict_out(c)


def list_conflicts(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> list[ConflictOut]:
    _get_row(db, ctx, run_id)
    rows = db.execute(select(AgentConflictRow).where(
        AgentConflictRow.run_id == run_id, AgentConflictRow.tenant_id == ctx.tenant_id)
        .order_by(AgentConflictRow.created_at, AgentConflictRow.id)).scalars()
    return [_conflict_out(c) for c in rows]


def resolve_conflict(db: Session, ctx: AuthContext, conflict_id: uuid.UUID, body: ConflictResolveIn) -> ConflictOut:
    c = db.execute(select(AgentConflictRow).where(
        AgentConflictRow.id == conflict_id, AgentConflictRow.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if c is None:
        raise NotFound("Conflict not found")
    if c.status == ConflictStatus.resolved.value:
        raise Conflict("Conflict already resolved")
    if body.chosen_agent is not None and body.chosen_agent not in c.agents:
        raise ValidationFailed("chosen_agent is not party to this conflict", details={"agents": c.agents})
    c.status, c.resolution, c.chosen_agent, c.resolved_by = (ConflictStatus.resolved.value, body.resolution,
                                                              body.chosen_agent, ctx.user_id)
    db.flush()
    audit.record(db, ctx, "agent_run.conflict_resolved", resource_type="agent_conflict", resource_id=c.id,
                 details={"run_id": str(c.run_id), "chosen_agent": body.chosen_agent})
    return _conflict_out(c)


def open_conflict_count(db: Session, ctx: AuthContext) -> int:
    return int(db.execute(select(func.count()).select_from(AgentConflictRow).where(
        AgentConflictRow.tenant_id == ctx.tenant_id, AgentConflictRow.status != "resolved")).scalar_one())
