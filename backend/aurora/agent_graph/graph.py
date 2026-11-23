"""The bounded supervisor graph (LangGraph). Pure orchestration: every side effect goes through `GraphDeps`.

Lifecycle is NOT owned here: the task engine decides when a run starts, pauses (approval/STOP), resumes or is cancelled.
Control-flow exceptions (Cancelled, SystemStopped, ApprovalRequired, TimeoutError) raised by deps propagate out of
`run_graph` unchanged; the last persisted checkpoint (written after every node) is the resume point. Routing decisions
are made by rules in this file, never by model output; agent output is untrusted data."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from ..contracts.agent_graph import WorkflowPhase, WorkflowStatus
from ..contracts.agent_roster import InvokeOut
from ..contracts.intelligence import Cancelled
from ..errors import ApprovalRequired, SystemStopped

MAX_PLAN_STEPS = 8
MAX_RETRIES = 1
RECURSION_LIMIT = 40  # hard LangGraph bound on node transitions (a normal run uses <= 10)
SUMMARY_CHARS = 2000
EVAL_CRITERIA: list[dict[str, Any]] = [
    {"name": "coverage", "description": "every plan step produced an answer relevant to the goal"},
    {"name": "faithfulness", "description": "the results are consistent with each other and make no unsupported claims"}]
NodeName = Literal["plan", "approve", "delegate", "collect", "evaluate", "synthesize", "end"]


class GraphState(TypedDict, total=False):
    goal: str
    agents: list[str]  # allowed worker agent keys
    max_steps: int
    max_tool_calls: int
    max_seconds: float
    require_plan_approval: bool
    plan_approved: bool
    plan: list[dict[str, Any]]
    plan_source: str  # agent | fallback_single_step
    plan_note: str | None
    results: dict[str, dict[str, Any]]  # step id -> summary of the worker invocation
    pending: list[str]  # step ids still to run in this delegate pass
    retries: int
    evaluation: dict[str, Any]
    answer: str | None
    step_count: int
    tool_calls: int
    elapsed: float  # seconds spent in previous attempts (resume safe)
    simulated: bool
    next: str
    phase: str
    final_status: str  # "" while running
    error: str | None
    limit: str | None


class LimitReached(Exception):  # noqa: N818 - internal control flow
    def __init__(self, which: str) -> None:
        super().__init__(which)
        self.which = which


@dataclass
class GraphDeps:
    invoke: Callable[[str, str, dict[str, Any]], InvokeOut]  # (agent_key, input_text, context)
    guard: Callable[[], None]  # cancel / STOP / deadline check; raises on stop
    checkpoint: Callable[[str, GraphState], None]  # persist after each node
    approve_plan: Callable[[GraphState], None]  # human-approval interrupt: raises ApprovalRequired until approved
    elapsed: Callable[[], float]  # total seconds spent on this workflow, across resumed attempts


def _clip(text: Any, n: int = SUMMARY_CHARS) -> str:
    s = text if isinstance(text, str) else json.dumps(text, default=str)
    return s[:n]


def summarize(out: InvokeOut) -> dict[str, Any]:
    o = out.output if isinstance(out.output, dict) else {}
    return {"agent": out.agent_key, "status": out.status, "summary": _clip(o.get("summary", "")),
            "confidence": o.get("confidence"), "tool_calls": out.tool_calls, "simulated": out.simulated,
            "provider_label": out.provider_label, "error": _clip(out.error, 500) if out.error else None}


def _step_id(value: Any, default: str) -> str:
    if value is None or value == "":
        return default
    if isinstance(value, int) and not isinstance(value, bool):
        return f"s{value}"
    text = str(value)
    return f"s{text}" if text.isdigit() else text


def parse_plan(output: dict[str, Any], allowed: list[str], cap: int) -> tuple[list[dict[str, Any]], str | None]:
    """Validate a planner output into [{id, agent, instruction, depends_on}]. Returns (plan, error); plan is empty on error."""
    raw: Any = output.get("plan") or output.get("steps")
    if raw is None and isinstance(output.get("summary"), str):
        try:
            raw = json.loads(output["summary"])
        except ValueError:
            raw = None
        if isinstance(raw, dict):
            raw = raw.get("plan") or raw.get("steps")
    if not isinstance(raw, list) or not raw:
        return [], "planner returned no structured plan"
    if len(raw) > cap:
        return [], f"plan has {len(raw)} steps, cap is {cap}"
    plan: list[dict[str, Any]] = []
    ids: set[str] = set()
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            return [], f"step {i} is not an object"
        # the roster planning agent emits {id:int, owner, title, depends_on:[int]}; the graph's own vocabulary is
        # {id, agent, instruction, depends_on}. Both are accepted; numeric ids become "s<n>".
        agent = item.get("agent", item.get("owner"))
        instr = item.get("instruction", item.get("title"))
        sid = _step_id(item.get("id"), f"s{i}")
        if agent not in allowed:
            return [], f"step {sid}: agent {agent!r} is not an allowed worker"
        if not isinstance(instr, str) or not instr.strip():
            return [], f"step {sid}: missing instruction"
        if sid in ids:
            return [], f"duplicate step id {sid}"
        deps = [_step_id(d, str(d)) for d in (item.get("depends_on") or [])]
        if any(d not in ids for d in deps):  # dependencies must reference EARLIER steps => acyclic by construction
            return [], f"step {sid}: depends_on must reference earlier steps"
        ids.add(sid)
        plan.append({"id": sid, "agent": agent, "instruction": instr.strip()[:4000], "depends_on": deps})
    return plan, None


def build_graph(deps: GraphDeps) -> Any:
    def spend(state: GraphState, n: int = 1) -> None:
        if state.get("step_count", 0) + n > state["max_steps"]:
            raise LimitReached("max_steps")
        if state.get("tool_calls", 0) > state["max_tool_calls"]:
            raise LimitReached("max_tool_calls")
        if deps.elapsed() > state["max_seconds"]:
            raise LimitReached("max_seconds")

    def call(state: GraphState, agent: str, text: str, context: dict[str, Any]) -> tuple[InvokeOut | None, GraphState]:
        """One bounded agent invocation: guard -> step cap -> invoke. A failing agent yields (None/failed), never a crash."""
        deps.guard()
        spend(state)
        upd: GraphState = {"step_count": state.get("step_count", 0) + 1}
        try:
            out = deps.invoke(agent, text, context)
        except (LimitReached, KeyboardInterrupt):
            raise
        except Exception as exc:  # noqa: BLE001 - failure isolation; control-flow exceptions are re-raised below
            if isinstance(exc, Cancelled | SystemStopped | ApprovalRequired | TimeoutError):
                raise
            failed = InvokeOut(agent_key=agent, run_id=uuid.UUID(int=0), status="failed", output={"summary": ""}, tool_calls=0,
                               simulated=False, error=f"{type(exc).__name__}: {exc}"[:500])
            return failed, upd
        upd["tool_calls"] = state.get("tool_calls", 0) + out.tool_calls
        upd["simulated"] = bool(state.get("simulated")) or out.simulated
        return out, upd

    def finish(state: GraphState, upd: GraphState, status: WorkflowStatus, *, limit: str | None = None,
               error: str | None = None) -> GraphState:
        upd.update({"next": "end", "final_status": status.value, "phase": WorkflowPhase.done.value, "limit": limit,
                    "error": error})
        return upd

    def limited(upd: GraphState, which: str) -> GraphState:
        return finish({}, upd, WorkflowStatus.limit_exceeded, limit=which, error=f"limit exceeded: {which}")

    # ---------------------------------------------------------------- nodes
    def plan_node(state: GraphState) -> GraphState:
        upd: GraphState = {"phase": WorkflowPhase.plan.value}
        allowed = state["agents"]
        cap = max(1, min(MAX_PLAN_STEPS, state["max_steps"] - 3))
        ctx = {"goal": state["goal"], "allowed_agents": allowed, "max_steps": cap,
               "format": "plan: list of {id, agent, instruction, depends_on}"}
        try:
            out, u = call(state, "planning", f"Decompose this goal into at most {cap} steps: {state['goal']}", ctx)
        except LimitReached as lr:
            return limited(upd, lr.which)
        assert out is not None  # nosec B101 - internal invariant / type narrowing, not a security control
        upd.update(u)
        plan, err = ([], f"planner {out.status}: {out.error or 'no output'}") if out.status != "succeeded" \
            else parse_plan(out.output if isinstance(out.output, dict) else {}, allowed, cap)
        if err:  # honest fallback: ONE step handed to the first allowed worker, flagged as such
            plan = [{"id": "s1", "agent": allowed[0], "instruction": state["goal"], "depends_on": []}]
            upd.update({"plan_source": "fallback_single_step", "plan_note": err})
        else:
            upd.update({"plan_source": "agent", "plan_note": None})
        upd["plan"] = plan
        upd["pending"] = [s["id"] for s in plan]
        upd["next"] = "approve" if state.get("require_plan_approval") and not state.get("plan_approved") else "delegate"
        return upd

    def approve_node(state: GraphState) -> GraphState:
        deps.guard()
        deps.approve_plan(state)  # raises ApprovalRequired until a bound approval exists; consumed here (single use)
        return {"plan_approved": True, "phase": WorkflowPhase.plan.value, "next": "delegate"}

    def delegate_node(state: GraphState) -> GraphState:
        upd: GraphState = {"phase": WorkflowPhase.delegate.value, "next": "collect"}
        results = dict(state.get("results", {}))
        by_id = {s["id"]: s for s in state["plan"]}
        merged: GraphState = dict(state)  # type: ignore[assignment]
        for sid in list(state.get("pending", [])):  # plan order == dependency order (parse_plan guarantees it)
            step = by_id[sid]
            blocked = [d for d in step["depends_on"] if results.get(d, {}).get("status") != "succeeded"]
            if blocked:
                results[sid] = {"agent": step["agent"], "status": "skipped", "summary": "",
                                "error": f"dependency not satisfied: {', '.join(blocked)}"}
                continue
            context = {"workflow_goal": state["goal"], "step_id": sid, "untrusted_dependency_outputs": {
                d: results[d]["summary"] for d in step["depends_on"]}}
            try:
                out, u = call(merged, step["agent"], step["instruction"], context)
            except LimitReached as lr:
                upd["results"] = results
                return limited(upd, lr.which)
            assert out is not None  # nosec B101 - internal invariant / type narrowing, not a security control
            merged.update(u)
            upd.update(u)
            results[sid] = summarize(out)
        upd["results"] = results
        upd["pending"] = []
        return upd

    def collect_node(state: GraphState) -> GraphState:
        deps.guard()
        res = state.get("results", {})
        failed = [k for k, v in res.items() if v.get("status") != "succeeded"]
        ok = len(res) - len(failed)
        return {"phase": WorkflowPhase.collect.value, "next": "evaluate",
                "evaluation": {"succeeded": ok, "failed": failed, "total": len(state["plan"])}}

    def evaluate_node(state: GraphState) -> GraphState:
        upd: GraphState = {"phase": WorkflowPhase.evaluate.value}
        facts = dict(state.get("evaluation", {}))
        total = max(1, facts.get("total", 1))
        facts["coverage"] = round(facts.get("succeeded", 0) / total, 4)
        facts["verdict"] = ("complete" if not facts["failed"] else "partial" if facts["succeeded"] else "failed")
        try:
            out, u = call(state, "evaluation", f"Judge whether these results satisfy the goal: {state['goal']}",
                          {"goal": state["goal"], "criteria": EVAL_CRITERIA, "untrusted_results": {
                              k: v.get("summary", "") for k, v in state.get("results", {}).items()}})
        except LimitReached as lr:
            upd["evaluation"] = facts
            return limited(upd, lr.which)
        assert out is not None  # nosec B101 - internal invariant / type narrowing, not a security control
        upd.update(u)
        facts["evaluator"] = summarize(out)  # advisory only: routing below is rule-based, never model-decided
        upd["evaluation"] = facts
        remaining = state["max_steps"] - upd.get("step_count", state.get("step_count", 0))
        if facts["failed"] and state.get("retries", 0) < MAX_RETRIES and remaining >= len(facts["failed"]) + 2:
            upd.update({"next": "delegate", "pending": list(facts["failed"]), "retries": state.get("retries", 0) + 1})
            return upd
        if not facts["succeeded"]:
            return finish(state, upd, WorkflowStatus.failed, error="no worker step succeeded")
        upd["next"] = "synthesize"
        return upd

    def synthesize_node(state: GraphState) -> GraphState:
        upd: GraphState = {"phase": WorkflowPhase.synthesize.value}
        try:
            out, u = call(state, "supervisor", f"Synthesize a final answer for: {state['goal']}",
                          {"goal": state["goal"], "untrusted_results": {
                              k: v.get("summary", "") for k, v in state.get("results", {}).items()},
                           "failed_steps": state.get("evaluation", {}).get("failed", []), "mode": "synthesize"})
        except LimitReached as lr:
            return limited(upd, lr.which)
        assert out is not None  # nosec B101 - internal invariant / type narrowing, not a security control
        upd.update(u)
        if out.status != "succeeded":
            return finish(state, upd, WorkflowStatus.failed, error=f"synthesis {out.status}: {out.error or ''}"[:500])
        upd["answer"] = summarize(out)["summary"]
        return finish(state, upd, WorkflowStatus.succeeded)

    nodes: dict[str, Callable[[GraphState], GraphState]] = {
        "plan": plan_node, "approve": approve_node, "delegate": delegate_node, "collect": collect_node,
        "evaluate": evaluate_node, "synthesize": synthesize_node}

    def wrap(name: str, fn: Callable[[GraphState], GraphState]) -> Callable[[GraphState], GraphState]:
        def run(state: GraphState) -> GraphState:
            upd = fn(state)
            upd["elapsed"] = deps.elapsed()
            merged: GraphState = {**state, **upd}  # type: ignore[typeddict-item]
            deps.checkpoint(name, merged)
            return upd
        return run

    g: StateGraph = StateGraph(GraphState)
    for name, fn in nodes.items():
        g.add_node(name, wrap(name, fn))  # type: ignore[call-overload]  # langgraph overloads cannot infer a TypedDict input from a closure
    route: dict[Hashable, str] = {**{n: n for n in nodes}, "end": END}
    g.add_conditional_edges(START, lambda s: s.get("next", "plan"), route)  # resume enters at the persisted `next`
    for name in nodes:
        g.add_conditional_edges(name, lambda s: s.get("next", "end"), route)
    return g.compile()


def run_graph(deps: GraphDeps, state: GraphState) -> GraphState:
    """Run (or resume) the graph from `state['next']` until it ends. Raises control-flow exceptions from deps."""
    final = build_graph(deps).invoke(dict(state), config={"recursion_limit": RECURSION_LIMIT})
    return dict(final)  # type: ignore[return-value]
