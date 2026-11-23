from __future__ import annotations

import uuid
from typing import Any

import pytest
from aurora import registry
from aurora.contracts.sandbox import SandboxRunStatus
from fastapi.testclient import TestClient

from .conftest import wait_task

API = "/api/v1/eval"


def _suite(client: TestClient, key: str) -> dict[str, Any]:
    return next(s for s in client.get(f"{API}/suites").json() if s["key"] == key)


def test_suites_listing_and_coding_availability(authed_client, fake_sandbox):
    suites = authed_client.get(f"{API}/suites").json()
    cats = {s["category"] for s in suites}
    assert cats == {"reasoning", "math", "coding", "retrieval", "tool_use", "long_horizon", "error_recovery"}
    assert _suite(authed_client, "coding-basic")["available"] is True
    assert all(s["licence"] == "CC0-1.0" and s["item_count"] > 0 for s in suites)


def test_coding_suite_unavailable_without_sandbox(authed_client):
    registry.unregister_service("sandbox")  # the real app registers the sandbox module; simulate it being absent
    s = _suite(authed_client, "coding-basic")
    assert s["available"] is False and "sandbox" in s["unavailable_reason"]
    r = authed_client.post(f"{API}/runs", json={"suite_keys": ["coding-basic"]})
    assert r.status_code == 503, r.text


def test_reload_picks_up_dataset_dir_and_reports_bad_lines(authed_client, settings):
    d = settings.datasets_path / "evaluation"
    d.mkdir(parents=True)
    good = ('{"id":"x-1","suite":"extra","version":"2","category":"math","prompt":"1+1?","checker":{"kind":"numeric"},'
            '"expected":2,"licence":"CC0-1.0","metadata":{}}')
    (d / "extra.jsonl").write_text(good + "\nnot json\n")
    r = authed_client.post(f"{API}/suites/reload")
    assert r.status_code == 200
    extra = next(s for s in r.json() if s["key"] == "extra")
    assert extra["item_count"] == 1 and extra["dataset_path"] == "evaluation/extra.jsonl" and extra["version"] == "2"


def test_perfect_run_scores_from_executed_items_and_is_flagged_simulated(authed_client, stub_llm, answers, start_run):
    stub_llm.handler = lambda msgs: answers[msgs[-1].content]
    run = start_run(["math-basic", "reasoning-basic", "retrieval-basic", "tool-use-basic", "long-horizon-basic",
                     "error-recovery-basic"])
    assert run["state"] == "completed"
    assert run["simulated"] is True and "not an LLM" in run["model_label"]
    assert run["overall"] == 1.0
    for s in run["scores"]:
        assert s["executed"] == s["total"] == s["passed"] and s["errors"] == 0 and s["score"] == 1.0
    items = authed_client.get(f"{API}/runs/{run['id']}/items?limit=200").json()["items"]
    assert len(items) == sum(s["total"] for s in run["scores"])
    assert all(i["verdict"] == "passed" and i["actual"] and i["tokens"] for i in items)


def test_wrong_answers_fail_and_filters_work(authed_client, stub_llm, start_run):
    stub_llm.script(["Answer: nonsense"])
    run = start_run(["math-basic"])
    s = run["scores"][0]
    assert s["failed"] == s["total"] == 8 and s["passed"] == 0 and s["score"] == 0.0
    items = authed_client.get(f"{API}/runs/{run['id']}/items?verdict=failed&suite_key=math-basic&limit=3").json()
    assert len(items["items"]) == 3 and items["next_cursor"]
    assert authed_client.get(f"{API}/runs/{run['id']}/items?verdict=passed").json()["items"] == []


def test_model_failure_is_error_not_fail_and_score_is_none(authed_client, stub_llm, start_run):
    stub_llm.fail_with = RuntimeError("provider down")
    run = start_run(["math-basic"], limit_items=3)
    s = run["scores"][0]
    assert s["errors"] == 3 and s["executed"] == 0 and s["failed"] == 0 and s["score"] is None
    assert run["overall"] is None and run["state"] == "completed"
    items = authed_client.get(f"{API}/runs/{run['id']}/items").json()["items"]
    assert {i["verdict"] for i in items} == {"error"} and all(i["actual"] is None for i in items)


def test_limit_items_is_seeded_and_deterministic(authed_client, stub_llm, answers, start_run):
    stub_llm.handler = lambda msgs: answers[msgs[-1].content]
    a = start_run(["math-basic"], limit_items=3, seed=7)
    b = start_run(["math-basic"], limit_items=3, seed=7)
    ids = lambda run: sorted(i["item_id"] for i in authed_client.get(f"{API}/runs/{run['id']}/items").json()["items"])  # noqa: E731
    assert len(ids(a)) == 3 and ids(a) == ids(b)
    assert a["scores"][0]["total"] == 3


def test_coding_runs_only_through_sandbox(authed_client, stub_llm, fake_sandbox, start_run):
    calls = {"n": 0}

    def handler(msgs: list) -> str:
        calls["n"] += 1
        return "```python\n# correct\ndef f(): pass\n```" if calls["n"] % 2 else "```python\ndef f(): pass\n```"
    stub_llm.handler = handler
    run = start_run(["coding-basic"])
    s = run["scores"][0]
    assert s["total"] == 6 and s["passed"] == 3 and s["failed"] == 3 and s["score"] == 0.5
    assert len(fake_sandbox.requests) == 6
    req = fake_sandbox.requests[0]
    assert req.purpose == "eval" and req.tests and not req.files  # solution.py is written by the sandbox itself


@pytest.mark.parametrize("status", [SandboxRunStatus.refused, SandboxRunStatus.error])
def test_sandbox_refusal_is_item_error(authed_client, stub_llm, fake_sandbox, start_run, status):
    fake_sandbox.status = status
    stub_llm.script(["```python\nx=1\n```"])
    run = start_run(["coding-basic"], limit_items=2)
    s = run["scores"][0]
    assert s["errors"] == 2 and s["executed"] == 0 and s["score"] is None


def test_cancel_run(authed_client, stub_llm):
    import time
    stub_llm.handler = lambda msgs: (time.sleep(0.05), "Answer: 1")[1]
    r = authed_client.post(f"{API}/runs", json={"suite_keys": ["math-basic", "reasoning-basic"]}).json()
    c = authed_client.post(f"{API}/runs/{r['id']}/cancel")
    assert c.status_code == 200 and c.json()["state"] == "cancelled" and c.json()["finished_at"]
    wait_task(authed_client, r["task_id"])
    assert authed_client.get(f"{API}/runs/{r['id']}").json()["state"] == "cancelled"
    assert authed_client.post(f"{API}/runs/{r['id']}/cancel").status_code == 409


def test_unknown_suite_and_validation(authed_client):
    assert authed_client.post(f"{API}/runs", json={"suite_keys": ["nope"]}).status_code == 422
    assert authed_client.post(f"{API}/runs", json={"suite_keys": []}).status_code == 422
    assert authed_client.post(f"{API}/runs", json={"suite_keys": ["math-basic"], "bogus": 1}).status_code == 422


def test_agent_key_without_runtime_yields_errors(authed_client, start_run):
    from aurora import registry
    registry.unregister_service("agent_runtime")
    run = start_run(["math-basic"], agent_key="reasoner", limit_items=2)
    s = run["scores"][0]
    assert s["errors"] == 2 and s["score"] is None
    item = authed_client.get(f"{API}/runs/{run['id']}/items").json()["items"][0]
    assert "agent runtime" in item["detail"]


def test_tenant_isolation_and_rbac(authed_client, stub_llm, answers, start_run, as_user, make_ctx, tenant_b):
    stub_llm.handler = lambda msgs: answers[msgs[-1].content]
    run = start_run(["math-basic"], limit_items=2)
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{API}/runs/{run['id']}").status_code == 404
    assert authed_client.get(f"{API}/runs/{run['id']}/items").status_code == 404
    assert authed_client.get(f"{API}/runs").json()["items"] == []
    assert authed_client.post(f"{API}/runs/{run['id']}/cancel").status_code == 404
    assert authed_client.post(f"{API}/baselines", json={"run_id": run["id"], "label": "x"}).status_code == 404
    viewer = make_ctx(permissions={"eval:read"})
    as_user(viewer)
    assert authed_client.get(f"{API}/suites").status_code == 200
    assert authed_client.post(f"{API}/runs", json={"suite_keys": ["math-basic"]}).status_code == 403
    assert authed_client.post(f"{API}/suites/reload").status_code == 403
    assert authed_client.post(f"{API}/baselines", json={"run_id": str(uuid.uuid4()), "label": "x"}).status_code == 403
    assert authed_client.post(f"{API}/gate", json={"candidate_run_id": run["id"], "baseline_id": run["id"]}).status_code == 403
    as_user(None)
    assert authed_client.get(f"{API}/suites").status_code == 401


def test_mutations_are_audited(authed_client, stub_llm, answers, start_run):
    stub_llm.handler = lambda msgs: answers[msgs[-1].content]
    run = start_run(["math-basic"], limit_items=1)
    authed_client.post(f"{API}/baselines", json={"run_id": run["id"], "label": "b"})
    authed_client.post(f"{API}/suites/reload")
    ev = authed_client.get("/api/v1/audit/events?limit=100")
    if ev.status_code != 200:
        pytest.skip("audit listing route unavailable")
    actions = {e["action"] for e in ev.json()["items"]}
    assert {"eval.run.create", "eval.baseline.create", "eval.suites.reload"} <= actions


def test_agent_key_uses_agent_runtime_stub(authed_client, start_run):
    from aurora import registry
    from aurora.contracts.agent_roster import InvokeOut

    seen: list[str] = []

    class Rt:
        def invoke(self, db, ctx, agent_key, input_text, **kw):  # noqa: ANN001, ANN003
            seen.append(agent_key)
            return InvokeOut(agent_key=agent_key, run_id=uuid.uuid4(), status="succeeded", simulated=True,
                             output={"summary": "Answer: 391"}, tool_calls=0, provider_label="stub agent")
    registry.register_service("agent_runtime", Rt())
    run = start_run(["math-basic"], agent_key="reasoner", limit_items=1, seed=0)
    assert seen == ["reasoner"] and run["simulated"] is True and run["model_label"] == "stub agent"
    assert run["scores"][0]["executed"] == 1
