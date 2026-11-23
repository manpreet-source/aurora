"""cognitive tests: real stored rows seeded directly (SQLite); no model, no network."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from aurora.agent_messages.models import AgentMessageRow, AgentRunRow
from aurora.agent_roster.models import RosterInvocation
from aurora.cognitive import calibration, records
from aurora.cognitive.task_kinds import KINDS
from aurora.collab.models import CollabFeedback
from aurora.contracts.cognitive import NO_CONSCIOUSNESS_STATEMENT, ReliabilityBin
from aurora.db import session_scope
from aurora.eval_bench.models import EvalBenchItem, EvalBenchRun
from aurora.tasks.models import TasksStep, TasksTask
from aurora.tools.models import ToolExecution
from fastapi.testclient import TestClient

U = uuid.UUID("11111111-1111-4111-8111-111111111111")


def seed(session_factory: Any, tenant: uuid.UUID, rows: Callable[[], list[Any]]) -> None:
    with session_scope(session_factory, tenant_id=tenant) as s:
        s.add_all(rows())
        s.commit()


def run_with_items(tenant: uuid.UUID, outcomes: list[tuple[str, str]], *, simulated: bool = False) -> list[Any]:
    """outcomes: (verdict, actual text). Returns [run, *items]."""
    run = EvalBenchRun(id=uuid.uuid4(), tenant_id=tenant, state="completed", simulated=simulated, created_by=U,
                       plan={"s1": {"category": "reasoning", "version": "1", "total": len(outcomes), "item_ids": []}})
    items = [EvalBenchItem(tenant_id=tenant, run_id=run.id, suite_key="s1", item_id=f"i{n}", verdict=v, actual=a, expected="")
             for n, (v, a) in enumerate(outcomes)]
    return [run, *items]


# ---- pure math -----------------------------------------------------------------------------------------------
def test_calibration_math_perfect_and_overconfident() -> None:
    perfect = [(1.0, True)] * 5 + [(0.0, False)] * 5
    bins = calibration.reliability_bins(perfect)
    assert calibration.ece(bins, 10) == pytest.approx(0.0)
    assert calibration.brier(perfect) == pytest.approx(0.0)
    over = [(0.9, False)] * 10
    b = calibration.reliability_bins(over)
    assert calibration.ece(b, 10) == pytest.approx(0.9)
    assert calibration.brier(over) == pytest.approx(0.81)
    assert b[9].count == 10 and b[9].accuracy == 0.0
    assert sum(x.count for x in calibration.reliability_bins([(1.0, True)])) == 1
    assert calibration.ece([], 0) is None and calibration.brier([]) is None
    assert isinstance(b[0], ReliabilityBin)


def test_parse_confidence() -> None:
    assert records.parse_confidence("Answer: 4. Confidence: 0.8") == 0.8
    assert records.parse_confidence("confidence = 75%") == 0.75
    assert records.parse_confidence("confidence: 7") is None
    assert records.parse_confidence("no stated value") is None
    assert records.parse_confidence(0.3) == 0.3 and records.parse_confidence(True) is None
    assert records.parse_confidence(1.5) is None


# ---- empty state is honest -----------------------------------------------------------------------------------
def test_empty_state(authed_client: TestClient) -> None:
    sa = authed_client.get("/api/v1/cognitive/self-assessment").json()
    assert sa["empty"] is True and sa["assessments"] == [] and sa["limits"]
    assert sa["statement"] == NO_CONSCIOUSNESS_STATEMENT
    cal = authed_client.get("/api/v1/cognitive/calibration").json()
    assert cal["n"] == 0 and cal["ece"] is None and cal["brier"] is None
    assert "no graded records" in cal["note"]
    assert authed_client.get("/api/v1/cognitive/errors").json() == []
    assert authed_client.get("/api/v1/cognitive/research-registry").json() == []


# ---- calibration / self-assessment from real records -----------------------------------------------------------
def test_calibration_from_eval_items_and_min_samples(authed_client: TestClient, session_factory: Any,
                                                      tenant_a: uuid.UUID) -> None:
    outs = [("passed", "x Confidence: 0.9")] * 6 + [("failed", "y Confidence: 0.9")] * 4 + [("passed", "no conf")]
    seed(session_factory, tenant_a, lambda: run_with_items(tenant_a, outs))
    cal = authed_client.get("/api/v1/cognitive/calibration", params={"min_samples": 10}).json()
    assert cal["n"] == 10 and cal["sources"] == {"eval_items": 10, "feedback": 0}
    assert cal["ece"] == pytest.approx(0.3) and cal["brier"] == pytest.approx(0.6 * 0.01 + 0.4 * 0.81)
    assert cal["bins"][9]["count"] == 10
    few = authed_client.get("/api/v1/cognitive/calibration").json()  # default min_samples 20
    assert few["n"] == 10 and few["ece"] is None and "at least 20" in few["note"]
    sa = authed_client.get("/api/v1/cognitive/self-assessment").json()
    a = sa["assessments"][0]
    assert a["area"] == "reasoning" and a["evidence_count"] == 11 and a["source"] == "eval_bench"
    assert a["accuracy"] == pytest.approx(7 / 11) and a["avg_confidence"] == pytest.approx(0.9)
    assert a["calibration_gap"] == pytest.approx(0.9 - 0.6)  # gap over the confident subset only
    assert sa["empty"] is False and "eval_bench" in sa["data_sources"]


def test_simulated_runs_excluded(authed_client: TestClient, session_factory: Any, tenant_a: uuid.UUID) -> None:
    seed(session_factory, tenant_a, lambda: run_with_items(tenant_a, [("passed", "Confidence: 0.9")] * 5, simulated=True))
    sa = authed_client.get("/api/v1/cognitive/self-assessment").json()
    assert sa["empty"] is True and any("simulated" in lim for lim in sa["limits"])
    assert authed_client.get("/api/v1/cognitive/calibration").json()["n"] == 0
    assert authed_client.get("/api/v1/cognitive/errors").json() == []


def test_feedback_with_agent_confidence(authed_client: TestClient, session_factory: Any, tenant_a: uuid.UUID) -> None:
    rid = uuid.uuid4()
    sim_rid = uuid.uuid4()

    def rows() -> list[Any]:
        base = {"tenant_id": tenant_a, "created_by": U, "status": "succeeded", "input_sha256": "0" * 64}
        return [RosterInvocation(agent_key="researcher", run_id=rid, output={"confidence": 0.7}, **base),
                RosterInvocation(agent_key="researcher", run_id=sim_rid, output={"confidence": 0.7}, simulated=True, **base),
                CollabFeedback(tenant_id=tenant_a, target_type="agent_run", target_id=str(rid), rating=1, correctness=True,
                               created_by=U),
                CollabFeedback(tenant_id=tenant_a, target_type="agent_run", target_id=str(sim_rid), rating=1,
                               correctness=True, created_by=U),
                CollabFeedback(tenant_id=tenant_a, target_type="message", target_id="m1", rating=-1, correctness=False,
                               created_by=U),
                CollabFeedback(tenant_id=tenant_a, target_type="message", target_id="m2", rating=1, correctness=None,
                               created_by=U)]
    seed(session_factory, tenant_a, rows)
    cal = authed_client.get("/api/v1/cognitive/calibration").json()
    assert cal["n"] == 1 and cal["sources"]["feedback"] == 1  # simulated and confidence-less excluded
    sa = authed_client.get("/api/v1/cognitive/self-assessment").json()
    by = {a["area"]: a for a in sa["assessments"]}
    assert by["researcher"]["evidence_count"] == 1 and by["researcher"]["avg_confidence"] == 0.7
    assert by["message"]["evidence_count"] == 1 and by["message"]["accuracy"] == 0.0  # correctness=None not counted
    assert by["message"]["avg_confidence"] is None and by["message"]["calibration_gap"] is None


def test_tenant_isolation(authed_client: TestClient, session_factory: Any, tenant_a: uuid.UUID,
                          tenant_b: uuid.UUID) -> None:
    seed(session_factory, tenant_b, lambda: run_with_items(tenant_b, [("passed", "Confidence: 0.9")] * 3))
    seed(session_factory, tenant_b, lambda: [TasksTask(tenant_id=tenant_b, created_by=U, kind="k", title="t",
                                                       status="failed", error="boom")])
    assert authed_client.get("/api/v1/cognitive/self-assessment").json()["empty"] is True
    assert authed_client.get("/api/v1/cognitive/errors").json() == []
    assert authed_client.get("/api/v1/cognitive/calibration").json()["n"] == 0


# ---- uncertainty -------------------------------------------------------------------------------------------------
def test_uncertainty_signals(authed_client: TestClient) -> None:
    post = lambda body: authed_client.post("/api/v1/cognitive/uncertainty", json=body).json()  # noqa: E731
    sure = post({"answer": "Paris is the capital of France.", "samples": ["Paris is the capital of France."]})
    assert sure["signals"]["sample_agreement"] == 1.0 and sure["signals"]["hedging"] == 0.0
    assert sure["uncertainty"] == 0.0 and sure["calibrated"] is False and sure["method"].startswith("heuristic")
    unsure = post({"answer": "Maybe it is Lyon, I think.", "samples": ["Paris", "Marseille"]})
    assert unsure["uncertainty"] > sure["uncertainty"] and unsure["signals"]["hedging"] > 0
    only = post({"answer": "Fine."})
    assert only["signals"]["sample_agreement"] is None and only["signals"]["evidence_coverage"] is None
    ev = post({"answer": "Fine.", "evidence_ids": [str(uuid.uuid4()), "not-a-uuid"]})
    assert ev["signals"]["evidence_coverage"] == 0.0 and ev["uncertainty"] == 0.5
    assert authed_client.post("/api/v1/cognitive/uncertainty", json={"answer": ""}).status_code == 422


# ---- knowledge limits ----------------------------------------------------------------------------------------------
def test_knowledge_limits_memory(authed_client: TestClient) -> None:
    empty = authed_client.post("/api/v1/cognitive/knowledge-limits", json={"query": "quarterly turbine maintenance"})
    assert empty.status_code == 200
    assert empty.json()["verdict"] in {"not_covered", "unknown"} and empty.json()["memory_hits"] == 0
    r = authed_client.post("/api/v1/memory/records", json={"content": "Turbine maintenance happens quarterly on site.",
                                                           "kind": "fact",
                                                           "source": {"type": "user"}})
    assert r.status_code == 201, r.text
    hit = authed_client.post("/api/v1/cognitive/knowledge-limits", json={"query": "turbine maintenance quarterly"}).json()
    assert hit["memory_hits"] >= 1 and hit["verdict"] in {"covered", "partial"} and hit["best_score"] > 0
    assert all("content" not in s for s in hit["top_sources"])
    miss = authed_client.post("/api/v1/cognitive/knowledge-limits", json={"query": "zebra migration patterns"}).json()
    assert miss["verdict"] in {"not_covered", "partial", "unknown"}
    assert any("zebra" in g for g in miss["gaps"]) or miss["verdict"] == "unknown"


# ---- trace summaries --------------------------------------------------------------------------------------------------
def test_trace_summary_run_and_task(authed_client: TestClient, session_factory: Any, tenant_a: uuid.UUID,
                                     tenant_b: uuid.UUID) -> None:
    run = AgentRunRow(id=uuid.uuid4(), tenant_id=tenant_a, goal="g", entry_agent="planner", status="succeeded", tool_calls=2, created_by=U)
    task = TasksTask(id=uuid.uuid4(), tenant_id=tenant_a, created_by=U, kind="eval.run", title="t", status="succeeded")
    other = AgentRunRow(id=uuid.uuid4(), tenant_id=tenant_b, goal="g", entry_agent="x", created_by=U)
    secret = "RAW-CHAIN-OF-THOUGHT-MARKER"
    seed(session_factory, tenant_a, lambda: [run, task, AgentMessageRow(
        tenant_id=tenant_a, run_id=run.id, seq=0, type="delegate", sender="planner", recipient="coder", content=secret,
        payload={"status": "ok", "scratchpad": secret}),
        TasksStep(tenant_id=tenant_a, task_id=task.id, index=0, name="load", status="succeeded", detail=secret)])
    seed(session_factory, tenant_b, lambda: [other])
    r = authed_client.post("/api/v1/cognitive/trace-summary", json={"run_id": str(run.id)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "agent_run" and body["raw_reasoning_included"] is False
    assert body["steps"] == [{"index": 0, "actor": "planner->coder", "action": "delegate", "outcome": "ok"}]
    assert secret not in r.text and "2 tool call" in body["summary"]
    t = authed_client.post("/api/v1/cognitive/trace-summary", json={"task_id": str(task.id)})
    assert t.json()["source"] == "task" and secret not in t.text and t.json()["steps"][0]["action"] == "load"
    assert authed_client.post("/api/v1/cognitive/trace-summary", json={"run_id": str(other.id)}).status_code == 404
    assert authed_client.post("/api/v1/cognitive/trace-summary", json={}).status_code == 422
    both = {"run_id": str(run.id), "task_id": str(task.id)}
    assert authed_client.post("/api/v1/cognitive/trace-summary", json=both).status_code == 422


# ---- error recognition ----------------------------------------------------------------------------------------------------
def test_recognised_errors(authed_client: TestClient, session_factory: Any, tenant_a: uuid.UUID) -> None:
    items = run_with_items(tenant_a, [("failed", "wrong"), ("passed", "ok"), ("error", "")])
    seed(session_factory, tenant_a, lambda: [
        *items,
        TasksTask(tenant_id=tenant_a, created_by=U, kind="k", title="t", status="failed", error="deadline exceeded"),
        TasksTask(tenant_id=tenant_a, created_by=U, kind="k", title="t", status="succeeded"),
        ToolExecution(tenant_id=tenant_a, tool="http_get", status="denied", args_hash="h", risk_level="low", created_by=U),
        ToolExecution(tenant_id=tenant_a, tool="calc", status="succeeded", args_hash="h", risk_level="low", created_by=U),
        AgentRunRow(tenant_id=tenant_a, goal="g", entry_agent="a", status="failed", error="boom", created_by=U)])
    errs = authed_client.get("/api/v1/cognitive/errors").json()
    by_src: dict[str, list[dict[str, Any]]] = {}
    for e in errs:
        by_src.setdefault(e["source"], []).append(e)
    assert {k: len(v) for k, v in by_src.items()} == {"task": 1, "tool_execution": 1, "agent_run": 1, "eval_item": 2}
    assert by_src["task"][0]["category"] == "timeout"
    assert by_src["tool_execution"][0]["category"] == "permission_denied"
    assert {e["category"] for e in by_src["eval_item"]} == {"incorrect_answer", "evaluation_error"}
    assert len(authed_client.get("/api/v1/cognitive/errors", params={"limit": 2}).json()) == 2


# ---- registry --------------------------------------------------------------------------------------------------------------
def test_registry_create_list_audit(authed_client: TestClient) -> None:
    body = {"title": "Non-invasive BCI decoding survey", "area": "bci", "summary": "Literature notes only.",
            "references": ["doi:10.0000/example"]}
    r = authed_client.post("/api/v1/cognitive/research-registry", json=body)
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["maturity"] == "experimental" and e["hardware_claims"] is False and e["area"] == "bci"
    assert authed_client.get("/api/v1/cognitive/research-registry").json()[0]["id"] == e["id"]
    bad = authed_client.post("/api/v1/cognitive/research-registry", json={**body, "area": "consciousness"})
    assert bad.status_code == 422
    assert authed_client.post("/api/v1/cognitive/research-registry", json={**body, "hardware_claims": True}).status_code == 422
    ev = authed_client.get("/api/v1/audit/events", params={"action": "cognitive.registry.create"})
    if ev.status_code == 200:
        assert "cognitive.registry.create" in ev.text


def test_registry_tenant_isolation(authed_client: TestClient, as_user: Any, make_ctx: Any, tenant_b: uuid.UUID) -> None:
    body = {"title": "t", "area": "other", "summary": "s"}
    assert authed_client.post("/api/v1/cognitive/research-registry", json=body).status_code == 201
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get("/api/v1/cognitive/research-registry").json() == []


# ---- RBAC -------------------------------------------------------------------------------------------------------------------
def test_rbac(authed_client: TestClient, as_user: Any, make_ctx: Any) -> None:
    as_user(make_ctx(permissions={"cognitive:read"}))
    assert authed_client.get("/api/v1/cognitive/calibration").status_code == 200
    for path, body in [("uncertainty", {"answer": "a"}), ("knowledge-limits", {"query": "q"}), ("trace-summary", {}),
                       ("research-registry", {"title": "t", "area": "bci", "summary": "s"})]:
        assert authed_client.post(f"/api/v1/cognitive/{path}", json=body).status_code == 403, path
    as_user(make_ctx(permissions={"cognitive:run"}))
    assert authed_client.get("/api/v1/cognitive/self-assessment").status_code == 403
    assert authed_client.get("/api/v1/cognitive/errors").status_code == 403
    assert authed_client.get("/api/v1/cognitive/research-registry").status_code == 403
    as_user(make_ctx(permissions=set()))
    assert authed_client.get("/api/v1/cognitive/calibration").status_code == 403


# ---- task kind ---------------------------------------------------------------------------------------------------------------
def test_task_kind_spec_and_handler(session_factory: Any, owner_ctx: Any, tenant_a: uuid.UUID) -> None:
    from contextlib import contextmanager

    from aurora.contracts.intelligence import ExecutionContext
    spec = KINDS[0]
    assert spec.kind == "cognitive.calibrate" and spec.required_permission == "cognitive:run"
    seed(session_factory, tenant_a, lambda: run_with_items(tenant_a, [("passed", "Confidence: 0.5")] * 4))

    class Emit:
        @contextmanager
        def session(self) -> Any:
            with session_scope(session_factory, tenant_id=tenant_a) as s:
                yield s

    res = spec.handler(ExecutionContext(owner_ctx), None, {"min_samples": 3}, Emit())  # type: ignore[arg-type]
    assert res["n"] == 4 and res["ece"] == pytest.approx(0.5)
