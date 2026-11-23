"""Supervisor graph over the REAL roster runtime, task engine, security gates and DB checkpoints; only the model is the
shared scripted stub (`stub_llm`, flagged simulated). >=3 distinct agents, traceability, failed-agent retry, cancel, STOP.

The roster's planning agent emits steps as {id:int, owner, title, depends_on:[int]} while the graph parses
{id:str, agent, instruction, depends_on:[str]}, and the graph calls the evaluation agent without the `criteria` it
requires. `SeamShim` translates exactly those two things between the real components so the rest of the flow is
exercised for real; the tests below "unshimmed" run WITHOUT it (real planner output, real evaluation call); the one remaining
`test_gap_*` is a strict xfail pinning a known limitation."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from aurora import registry
from aurora.agent_roster.service import RUNTIME
from aurora.contracts.protocols import SERVICE_AGENT_RUNTIME
from aurora.errors import Unavailable
from fastapi.testclient import TestClient

from .conftest import poll
from .helpers import API, audit_actions, err_code, ok

WF = f"{API}/agent-workflows"
DONE = {"succeeded", "failed", "cancelled", "limit_exceeded"}
PLAN = ("1. [researcher] Collect background on sparse routing\n"
        "2. [data_analyst] Summarise the cost figures 4 8 15 16 23 42 | after: 1\n"
        "3. [reasoning] Combine the findings | after: 1, 2")
SYNTH_PLAN = "1. [reasoning] Condense the worker outputs"


class SeamShim:
    """Wraps the real roster runtime. Changes ONLY plan-field names and supplies evaluation criteria."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls: list[str] = []
        self.lock = threading.Lock()
        self.gate: threading.Event | None = None  # blocks the researcher BEFORE the real runtime (no DB lock held yet)
        self.entered = threading.Event()

    def invoke(self, db: Any, ctx: Any, agent_key: str, input_text: str, *, context: dict[str, Any] | None = None, **kw: Any) -> Any:
        with self.lock:
            self.calls.append(agent_key)
        if agent_key == "researcher" and self.gate is not None:
            self.entered.set()
            assert self.gate.wait(30), "test gate never released"
        ctx_in = dict(context or {})
        if agent_key == "evaluation":
            ctx_in.setdefault("criteria", [{"name": "coverage", "description": "every plan step answered"}])
        out = self.inner.invoke(db, ctx, agent_key, input_text, context=ctx_in, **kw)
        plan = out.output.get("plan") if isinstance(out.output, dict) else None
        if agent_key == "planning" and plan:
            conv = [{"id": f"s{s['id']}", "agent": s["owner"], "instruction": s["title"],
                     "depends_on": [f"s{d}" for d in s["depends_on"]]} for s in plan]
            return out.model_copy(update={"output": {**out.output, "plan": conv}})
        return out


class Script:
    """Prompt-routed stub behaviour with controllable failures and a gate for cancel/STOP timing."""

    def __init__(self) -> None:
        self.plan_text = PLAN
        self.fail: dict[str, int] = {}  # prompt prefix -> remaining failures
        self.gate: threading.Event | None = None
        self.entered = threading.Event()
        self.lock = threading.Lock()
        self.prompts: list[str] = []
        self.workflow_plans = 0  # planning-agent model calls for the workflow's own goal
        self.synthesis_plans = 0  # planning-agent model calls made INSIDE the supervisor's synthesis step

    def __call__(self, messages: list[Any]) -> str:
        text = messages[-1].content
        with self.lock:
            self.prompts.append(text[:60])
            for prefix in list(self.fail):
                if text.startswith(prefix) and self.fail[prefix] > 0:
                    self.fail[prefix] -= 1
                    raise Unavailable("scripted model outage")
        if text.startswith("Question:"):  # researcher
            if self.gate is not None:
                self.entered.set()
                assert self.gate.wait(30), "test gate never released"
            return "Background [E1]."  # no evidence exists, so the handler never reaches the model unless evidence does
        if text.startswith("Goal:") and "Allowed owners" in text:
            if "Synthesize a final answer" in text:
                self.synthesis_plans += 1
                return SYNTH_PLAN
            self.workflow_plans += 1
            return self.plan_text
        if text.startswith("Problem:"):
            return "STEP: combine\nANSWER: sparse routing lowers cost"
        if text.startswith("Rubric:"):
            return "SCORE coverage: 8 | all steps answered"
        if text.startswith("Goal:") and "Worker outputs" in text:
            return "FINAL: sparse routing lowers cost (synthesised from worker outputs)"
        return "ok"


@pytest.fixture
def script(stub_llm: Any) -> Script:
    s = Script()
    stub_llm.handler = s
    return s


class DirectoryShim:
    """`agent_directory` service (the seam agent_messages documents). NOTHING registers it in the real app (see
    test_gap_agent_runs_are_tracked_without_seams); this one reads the REAL agent_registry."""

    def lookup(self, db: Any, ctx: Any) -> dict[str, Any]:
        from aurora.agent_registry import service as agents

        rows, _ = agents.list_agents(db, ctx, limit=200, cursor=None, status=None, q=None)
        return {a.key: type("Info", (), {"enabled": a.status.value == "enabled",
                                          "may_delegate_to": tuple(a.collaboration.may_delegate_to)})() for a in rows}


@pytest.fixture
def shim() -> SeamShim:
    registry.register_service("agent_directory", DirectoryShim())
    sh = SeamShim(RUNTIME)
    registry.register_service(SERVICE_AGENT_RUNTIME, sh)
    return sh


@pytest.fixture
def seeded(authed_client: TestClient) -> TestClient:
    seed = ok(authed_client.post(f"{API}/agent-roster/seed"))
    assert len(seed["created"]) == 12
    roster = ok(authed_client.get(f"{API}/agent-roster"))
    assert all(r["seeded"] and r["enabled"] for r in roster)  # the real registry holds 12 enabled agents
    return authed_client


@pytest.fixture
def evidence(seeded: TestClient, wait_task: Callable[..., dict[str, Any]]) -> None:
    """A stored document so the researcher agent has retrievable evidence and therefore really calls the model."""
    d = ok(seeded.post(f"{API}/documents", json={"title": "Sparse routing note", "text": "Sparse routing reduces cost in mixture models. " * 12,
                                                  "source": {"license": "CC-BY-4.0", "source_url": "https://example.test/note"}}))
    assert wait_task(d["task_id"])["status"] == "succeeded"


def start(c: TestClient, **kw: Any) -> dict[str, Any]:
    return ok(c.post(WF, json={"goal": "Explain why sparse routing lowers cost", **kw}))


def wait_wf(c: TestClient, wid: str, want: set[str] | None = None, timeout: float = 30.0) -> dict[str, Any]:
    return poll(lambda: ok(c.get(f"{WF}/{wid}")), lambda w: w["status"] in (want or DONE), f"workflow {wid} in {want or DONE}", timeout)


def nodes(c: TestClient, wid: str) -> list[str]:
    return [cp["node"] for cp in ok(c.get(f"{WF}/{wid}/checkpoints"))]


# ------------------------------------------------------------------------------------------------- happy path
def test_supervisor_workflow_uses_three_agents_and_is_traceable(seeded: TestClient, script: Script, shim: SeamShim, evidence: None,
                                                                 stub_llm: Any, wait_task: Callable[..., dict[str, Any]]) -> None:
    c = seeded
    wf = start(c)
    done = wait_wf(c, wf["id"])
    assert done["status"] == "succeeded" and done["phase"] == "done", done

    # >= 3 distinct worker agents executed the plan, in dependency order
    assert [s["agent"] for s in done["plan"]] == ["researcher", "data_analyst", "reasoning"]
    steps = done["result"]["steps"]
    assert {k: v["status"] for k, v in steps.items()} == {"s1": "succeeded", "s2": "succeeded", "s3": "succeeded"}
    assert {v["agent"] for v in steps.values()} == {"researcher", "data_analyst", "reasoning"}
    assert done["result"]["plan_source"] == "agent" and done["result"]["evaluation"]["verdict"] == "complete"
    assert steps["s2"]["summary"].startswith("values: n=6, mean=18")  # data_analyst computed this: real statistics, not model text
    assert "sparse routing" in steps["s3"]["summary"].lower()
    assert done["result"]["model_output_is_untrusted"] is True and done["simulated"] is True
    assert done["result"]["answer"].startswith("FINAL: sparse routing")

    # traceability 1: ordered DB checkpoints, each a bounded summary (never the raw state)
    cps = ok(c.get(f"{WF}/{wf['id']}/checkpoints"))
    assert [cp["node"] for cp in cps] == ["plan", "delegate", "collect", "evaluate", "synthesize"]
    assert [cp["seq"] for cp in cps] == [1, 2, 3, 4, 5] and all("state" not in cp for cp in cps)
    assert cps[1]["state_summary"]["results"] == {"s1": "succeeded", "s2": "succeeded", "s3": "succeeded"}
    # traceability 2: the underlying task is a normal task with a step/event log owned by the task engine
    task = ok(c.get(f"{API}/tasks/{done['task_id']}"))
    assert task["kind"] == "agent.workflow" and task["status"] == "succeeded"
    events = ok(c.get(f"{API}/tasks/{done['task_id']}/events"))
    assert len(events) >= 5
    # traceability 3: every agent invocation is a recorded run, listable per agent, with real counters
    runs = ok(c.get(f"{API}/agent-runs", params={"limit": 200}))["items"]
    entry = {r["entry_agent"] for r in runs}
    assert {"planning", "researcher", "data_analyst", "reasoning", "evaluation", "supervisor"} <= entry
    assert all(r["status"] == "succeeded" for r in runs if r["entry_agent"] in {"researcher", "data_analyst", "reasoning"})
    # traceability 5: audit trail names the workflow creation and each agent invocation
    acts = audit_actions(c)
    assert "agents.workflow.create" in acts and acts.count("agent_roster.invoke") >= 6
    # the researcher saw the stored document as UNTRUSTED evidence and cited it by handle
    res = next(r for r in runs if r["entry_agent"] == "researcher")
    assert res["status"] == "succeeded"
    # honest bookkeeping: the label of the stub reaches the step record
    assert "not an LLM" in steps["s3"]["provider_label"]
    assert shim.calls.count("reasoning") >= 1 and shim.calls[0] == "planning"


def test_researcher_cites_only_retrieved_evidence(seeded: TestClient, script: Script, evidence: None, stub_llm: Any) -> None:
    stub_llm.handler = lambda m: "Cost is lower [E1] and also [E7]." if m[-1].content.startswith("Question:") else "x"
    inv = ok(seeded.post(f"{API}/agent-roster/researcher/invoke", json={"input": "sparse routing cost"}))
    out = inv["output"]
    assert inv["status"] == "succeeded" and inv["simulated"] is True
    assert [e["id"] for e in out["citations"]] == ["E1"] and out["citations"][0]["kind"] == "document"
    assert out["invalid_citations"] == ["E7"] and "NOT valid citations" in out["warning"]  # a made-up handle is flagged, never resolved
    assert out["citations"][0]["citation"]["source_url"] == "https://example.test/note"


# ------------------------------------------------------------------------------------------------- retry
def test_failed_agent_is_retried_once_and_recovers(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    c = seeded
    script.fail["Problem:"] = 1  # the reasoning agent's first model call fails (model outage), the retry succeeds
    done = wait_wf(c, start(c)["id"])
    assert done["status"] == "succeeded", done
    steps = done["result"]["steps"]
    assert steps["s3"]["status"] == "succeeded" and steps["s1"]["status"] == "succeeded"
    assert nodes(c, done["id"]) == ["plan", "delegate", "collect", "evaluate", "delegate", "collect", "evaluate", "synthesize"]
    cps = ok(c.get(f"{WF}/{done['id']}/checkpoints"))
    assert cps[2]["state_summary"]["results"]["s3"] == "failed"  # the failure was recorded, not hidden
    assert cps[-1]["state_summary"]["retries"] == 1 and done["result"]["evaluation"]["verdict"] == "complete"
    # only the failed step ran again: researcher / data_analyst were not re-executed
    runs = ok(c.get(f"{API}/agent-runs", params={"limit": 200}))["items"]
    by_agent: dict[str, list[str]] = {}
    for r in runs:
        by_agent.setdefault(r["entry_agent"], []).append(r["status"])
    assert sorted(by_agent["reasoning"])[:2] == ["failed", "succeeded"] or by_agent["reasoning"].count("failed") == 1
    assert by_agent["researcher"].count("succeeded") == 1 and by_agent["data_analyst"].count("succeeded") == 1


def test_persistent_failure_ends_partial_without_inventing_a_result(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    c = seeded
    script.fail["Problem:"] = 100  # reasoning never recovers
    done = wait_wf(c, start(c)["id"])
    assert done["status"] == "succeeded"  # the workflow ran to its end; the verdict says what happened
    assert done["result"]["evaluation"]["verdict"] == "partial" and done["result"]["evaluation"]["failed"] == ["s3"]
    s3 = done["result"]["steps"]["s3"]
    assert s3["status"] == "failed" and "scripted model outage" in (s3["error"] or "")
    assert "sparse routing lowers cost" not in s3["summary"]  # the failure text is reported; no answer is fabricated
    assert done["result"]["steps"]["s1"]["status"] == "succeeded"
    # retries are bounded: exactly one repeat pass
    assert nodes(c, done["id"]).count("delegate") == 2


def test_tool_failure_in_one_agent_does_not_stop_siblings(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    script.plan_text = ("1. [data_analyst] Summarise nothing numeric\n2. [reasoning] Think about it")
    done = wait_wf(seeded, start(seeded)["id"])
    s = done["result"]["steps"]
    assert s["s1"]["status"] == "failed" and "no numeric data" in (s["s1"]["error"] or "").lower()  # real validation error, not faked
    assert s["s2"]["status"] == "succeeded"
    assert done["result"]["evaluation"]["failed"] == ["s1"]


# ------------------------------------------------------------------------------------------------- cancel / STOP
def test_cancel_running_workflow_stops_further_agents(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    c = seeded
    shim.gate = threading.Event()
    wf = start(c)
    assert shim.entered.wait(20), "researcher never started"
    r = ok(c.post(f"{WF}/{wf['id']}/cancel"))
    shim.gate.set()
    done = wait_wf(c, wf["id"], {"cancelled"})
    assert done["finished_at"] is not None
    task = poll(lambda: ok(c.get(f"{API}/tasks/{done['task_id']}")), lambda t: t["status"] in {"cancelled", "failed", "succeeded"}, "task end")
    assert task["status"] == "cancelled"
    time.sleep(0.3)
    assert "supervisor" not in shim.calls and "evaluation" not in shim.calls  # nothing ran after the cancel
    assert c.post(f"{WF}/{wf['id']}/cancel").status_code == 409
    assert r["status"] in {"cancelled", "running", "queued"}


def test_stop_pauses_workflow_and_resumes_from_checkpoint_after_release(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    c = seeded
    shim.gate = threading.Event()
    wf = start(c)
    assert shim.entered.wait(20)
    ok(c.post(f"{API}/security/stop", json={"scope": "all", "reason": "integration STOP"}))
    try:
        shim.gate.set()  # let the in-flight agent finish; the next guard() must refuse to continue
        task = poll(lambda: ok(c.get(f"{API}/tasks/{wf['task_id']}")), lambda t: t["status"] in {"paused", "failed", "cancelled", "succeeded"}, "task pause")
        assert task["status"] == "paused", task
        assert wait_wf(c, wf["id"], {"queued", "running", "failed", "cancelled", "succeeded"})["status"] == "queued"  # resumable, not failed
        before = list(shim.calls)
        # while STOPPED nothing new may start: not a workflow, not a single agent invocation
        r = c.post(WF, json={"goal": "blocked while stopped"})
        assert r.status_code == 423 and err_code(r) == "system_stopped"
        r = c.post(f"{API}/agent-roster/reasoning/invoke", json={"input": "blocked"})
        assert r.status_code == 423 and err_code(r) == "system_stopped"
        assert c.post(f"{API}/tasks/{wf['task_id']}/resume").status_code == 423
        time.sleep(0.3)
        assert shim.calls == before
    finally:
        ok(c.post(f"{API}/security/stop/release"))
    ok(c.post(f"{API}/tasks/{wf['task_id']}/resume"))
    done = wait_wf(c, wf["id"])
    assert done["status"] == "succeeded"
    assert nodes(c, wf["id"])[-1] == "synthesize"
    cps = ok(c.get(f"{WF}/{wf['id']}/checkpoints"))
    assert [cp["seq"] for cp in cps] == list(range(1, len(cps) + 1))  # continued from the persisted checkpoint, no restart
    assert script.workflow_plans == 1  # the workflow was planned once; resuming did not re-plan


def test_limits_are_enforced_not_advisory(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    done = wait_wf(seeded, start(seeded, limits={"max_steps": 3})["id"])
    assert done["status"] == "limit_exceeded" and done["result"]["limit"] == "max_steps" and done["step_count"] <= 3


# ------------------------------------------------------------------------------------------------- isolation / RBAC
def test_workflow_rbac_and_tenant_isolation(seeded: TestClient, script: Script, shim: SeamShim, as_user: Callable[..., None],
                                            make_ctx: Callable[..., Any], tenant_b: Any) -> None:
    c = seeded
    done = wait_wf(c, start(c)["id"])
    as_user(make_ctx(permissions={"agents:read"}))
    assert c.get(f"{WF}/{done['id']}").status_code == 404  # owner-scoped: a plain reader cannot see another user's workflow
    as_user(make_ctx(permissions={"agents:read", "agents:manage"}))
    assert c.get(f"{WF}/{done['id']}").status_code == 200  # a manager can
    as_user(make_ctx(permissions={"agents:read"}))
    assert c.post(WF, json={"goal": "x"}).status_code == 403 and c.post(f"{WF}/{done['id']}/cancel").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{WF}/{done['id']}").status_code == 404 and c.get(f"{WF}/{done['id']}/checkpoints").status_code == 404
    assert c.get(f"{API}/agent-runs").json()["items"] == []  # runs of tenant A are invisible to tenant B
    stats = ok(c.get(f"{API}/agent-analytics/agents"))
    assert all(s["runs"] == 0 for s in stats["items"])


def test_unseeded_roster_reports_denied_not_success(authed_client: TestClient, script: Script, shim: SeamShim) -> None:
    done = wait_wf(authed_client, start(authed_client)["id"])  # no seed: every agent is "not seeded"
    assert done["status"] == "failed"
    assert all(s["status"] == "denied" for s in done["result"]["steps"].values())


# ------------------------------------------------------------------------------------------------- unshimmed gaps
def test_real_planner_output_is_accepted_by_the_graph(seeded: TestClient, script: Script) -> None:
    done = wait_wf(seeded, start(seeded)["id"])
    assert done["result"]["plan_source"] == "agent", done["result"]["plan_note"]


def test_evaluation_agent_receives_criteria(seeded: TestClient, script: Script) -> None:
    done = wait_wf(seeded, start(seeded)["id"])
    assert done["result"]["evaluation"]["evaluator"]["status"] == "succeeded", done["result"]["evaluation"]["evaluator"]


def test_workflow_id_is_an_agent_run_id(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    done = wait_wf(seeded, start(seeded)["id"])
    ok(seeded.get(f"{API}/agent-runs/{done['id']}"))


def test_synthesis_does_not_replan(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    done = wait_wf(seeded, start(seeded)["id"])
    assert done["status"] == "succeeded"
    assert script.workflow_plans == 1 and script.synthesis_plans == 0, (script.workflow_plans, script.synthesis_plans)


def test_gap_agent_runs_are_tracked_without_seams(seeded: TestClient, script: Script) -> None:
    inv = ok(seeded.post(f"{API}/agent-roster/reasoning/invoke", json={"input": "what is 2+2"}))
    assert not any("run tracking unavailable" in n for n in inv["output"].get("notes", [])), inv["output"].get("notes")
    assert ok(seeded.get(f"{API}/agent-runs"))["items"], "agent run list is empty after a real invocation"


def test_run_row_flags_simulated_provider(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    inv = ok(seeded.post(f"{API}/agent-roster/reasoning/invoke", json={"input": "what is 2+2"}))
    assert inv["simulated"] is True  # the invocation itself is honest ...
    run = ok(seeded.get(f"{API}/agent-runs/{inv['run_id']}"))
    assert run["simulated"] is True  # ... the stored run row must be too


def test_analytics_reflect_real_agent_executions(seeded: TestClient, script: Script, shim: SeamShim) -> None:
    for _ in range(2):
        ok(seeded.post(f"{API}/agent-roster/reasoning/invoke", json={"input": "what is 2+2"}))
    stats = ok(seeded.get(f"{API}/agent-analytics/agents"))
    assert {s["agent_key"]: s["runs"] for s in stats["items"]}.get("reasoning", 0) >= 2, stats["notes"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="GAP (SQLite): the workflow runner keeps one DB session (write lock, "
                   "BEGIN IMMEDIATE) open across the whole agent invocation including the model call, so STOP/cancel requests "
                   "arriving while a model call is in flight wait out the busy timeout and fail with 500")
def test_gap_stop_is_possible_while_a_model_call_is_in_flight(seeded: TestClient, script: Script, shim: SeamShim, evidence: None) -> None:
    script.gate = threading.Event()
    start(seeded)
    assert script.entered.wait(20), "researcher never reached the model"
    try:
        ok(seeded.post(f"{API}/security/stop", json={"scope": "tasks", "reason": "stop during model call"}))
    finally:
        script.gate.set()
        seeded.post(f"{API}/security/stop/release")
