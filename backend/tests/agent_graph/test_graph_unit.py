"""Pure graph tests (no DB, no HTTP): bounds, failure isolation, fallbacks, resume-from-checkpoint."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from aurora.agent_graph.graph import GraphDeps, GraphState, parse_plan, run_graph
from aurora.contracts.agent_roster import InvokeOut
from aurora.contracts.intelligence import Cancelled
from aurora.errors import ApprovalRequired

WORKERS = ["researcher", "data_analyst"]
PLAN = [{"id": "a", "agent": "researcher", "instruction": "x", "depends_on": []},
        {"id": "b", "agent": "data_analyst", "instruction": "y", "depends_on": ["a"]}]


def make_state(**kw: Any) -> GraphState:
    s: GraphState = {"goal": "g", "agents": WORKERS, "max_steps": 20, "max_tool_calls": 30, "max_seconds": 60.0,
                     "require_plan_approval": False, "plan_approved": False, "plan": [], "results": {}, "pending": [],
                     "retries": 0, "step_count": 0, "tool_calls": 0, "elapsed": 0.0, "simulated": False,
                     "next": "plan", "phase": "plan", "final_status": "", "error": None, "limit": None}
    s.update(kw)  # type: ignore[typeddict-item]
    return s


class Rig:
    def __init__(self, plan: Any = PLAN, fail: set[str] | None = None, status: dict[str, str] | None = None) -> None:
        self.plan, self.fail, self.status = plan, fail or set(), status or {}
        self.calls: list[str] = []
        self.checkpoints: list[tuple[str, GraphState]] = []
        self.guards = 0
        self.guard_error: Exception | None = None
        self.approved = True

    def deps(self) -> GraphDeps:
        def invoke(agent: str, text: str, ctx: dict[str, Any]) -> InvokeOut:
            self.calls.append(agent)
            if agent in self.fail:
                raise RuntimeError("agent exploded")
            out: dict[str, Any] = {"summary": f"{agent} ok"}
            if agent == "planning" and self.plan is not None:
                out["plan"] = self.plan
            return InvokeOut(agent_key=agent, run_id=uuid.uuid4(), status=self.status.get(agent, "succeeded"),
                             output=out, tool_calls=1, simulated=True)

        def guard() -> None:
            self.guards += 1
            if self.guard_error:
                raise self.guard_error

        def approve(_s: GraphState) -> None:
            if not self.approved:
                raise ApprovalRequired("needs approval", details={"approval_id": str(uuid.uuid4())})

        return GraphDeps(invoke=invoke, guard=guard, checkpoint=lambda n, s: self.checkpoints.append((n, dict(s))),
                         approve_plan=approve, elapsed=lambda: 0.0)


def test_happy_path_node_order_and_checkpoint_per_node() -> None:
    rig = Rig()
    final = run_graph(rig.deps(), make_state())
    assert final["final_status"] == "succeeded" and final["answer"] == "supervisor ok"
    assert [n for n, _ in rig.checkpoints] == ["plan", "delegate", "collect", "evaluate", "synthesize"]
    assert rig.calls == ["planning", "researcher", "data_analyst", "evaluation", "supervisor"]
    assert final["step_count"] == 5 and final["simulated"] is True and rig.guards >= 5


def test_step_cap_is_hard() -> None:
    rig = Rig()
    final = run_graph(rig.deps(), make_state(max_steps=3))
    assert final["final_status"] == "limit_exceeded" and final["limit"] == "max_steps"
    assert final["step_count"] <= 3 and len(rig.calls) <= 3


def test_tool_call_cap() -> None:
    rig = Rig()
    final = run_graph(rig.deps(), make_state(max_tool_calls=1))
    assert final["final_status"] == "limit_exceeded" and final["limit"] == "max_tool_calls"


def test_planner_garbage_falls_back_and_is_flagged() -> None:
    rig = Rig(plan=[{"id": "x", "agent": "not_allowed", "instruction": "i"}])
    final = run_graph(rig.deps(), make_state())
    assert final["plan_source"] == "fallback_single_step" and "not an allowed worker" in final["plan_note"]
    assert [s["agent"] for s in final["plan"]] == ["researcher"]


def test_worker_failure_is_isolated_retried_once_then_partial() -> None:
    rig = Rig(fail={"data_analyst"})
    final = run_graph(rig.deps(), make_state())
    assert final["final_status"] == "succeeded"  # researcher result still synthesised
    assert final["evaluation"]["verdict"] == "partial" and final["evaluation"]["failed"] == ["b"]
    assert final["retries"] == 1 and rig.calls.count("data_analyst") == 2  # bounded: exactly one retry
    assert "agent exploded" in final["results"]["b"]["error"]


def test_all_workers_failing_fails_without_synthesis() -> None:
    rig = Rig(fail={"researcher"})
    final = run_graph(rig.deps(), make_state())
    assert final["final_status"] == "failed" and "supervisor" not in rig.calls
    assert final["results"]["b"]["status"] == "skipped"


def test_cancellation_between_nodes_propagates_with_checkpoint_kept() -> None:
    rig = Rig()
    deps = rig.deps()
    orig = deps.checkpoint

    def cp(n: str, s: GraphState) -> None:
        orig(n, s)
        if n == "plan":
            rig.guard_error = Cancelled("user")

    deps.checkpoint = cp
    with pytest.raises(Cancelled):
        run_graph(deps, make_state())
    assert [n for n, _ in rig.checkpoints] == ["plan"]


def test_approval_interrupt_then_resume_from_checkpoint() -> None:
    rig = Rig()
    rig.approved = False
    with pytest.raises(ApprovalRequired):
        run_graph(rig.deps(), make_state(require_plan_approval=True))
    assert [n for n, _ in rig.checkpoints] == ["plan"] and rig.calls == ["planning"]
    saved = rig.checkpoints[-1][1]
    assert saved["next"] == "approve"
    rig.approved = True
    final = run_graph(rig.deps(), saved)  # a new process resumes from the persisted state
    assert final["final_status"] == "succeeded" and rig.calls.count("planning") == 1 and final["plan_approved"]


def test_parse_plan_rules() -> None:
    ok, err = parse_plan({"plan": PLAN}, WORKERS, 8)
    assert err is None and len(ok) == 2
    assert parse_plan({"plan": PLAN}, WORKERS, 1)[1] == "plan has 2 steps, cap is 1"
    fwd = [{"id": "a", "agent": "researcher", "instruction": "x", "depends_on": ["b"]},
           {"id": "b", "agent": "researcher", "instruction": "y"}]
    assert "earlier steps" in (parse_plan({"plan": fwd}, WORKERS, 8)[1] or "")  # cycles/forward refs rejected
    assert parse_plan({"summary": "just prose"}, WORKERS, 8)[0] == []
    assert parse_plan({"summary": '{"plan": [{"agent": "researcher", "instruction": "q"}]}'}, WORKERS, 8)[0][0]["id"] == "s1"


def test_parse_plan_accepts_the_roster_planner_format() -> None:
    from aurora.agent_graph.graph import parse_plan

    raw = {"plan": [{"id": 1, "owner": "researcher", "title": "Find sources", "depends_on": []},
                    {"id": 2, "owner": "reasoning", "title": "Combine", "depends_on": [1]}]}
    plan, err = parse_plan(raw, ["researcher", "reasoning"], 8)
    assert err is None
    assert plan == [{"id": "s1", "agent": "researcher", "instruction": "Find sources", "depends_on": []},
                    {"id": "s2", "agent": "reasoning", "instruction": "Combine", "depends_on": ["s1"]}]
    _, err = parse_plan(raw, ["researcher"], 8)  # an owner outside the allowed workers is still rejected
    assert err and "not an allowed worker" in err
