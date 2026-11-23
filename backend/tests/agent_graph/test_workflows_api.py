"""End-to-end through the real app, auth, RBAC, task engine (file SQLite) and DB checkpoints, with a STUB runtime."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from typing import Any

from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

from .conftest import BASE, StubRuntime


def start(c: TestClient, **kw: Any) -> dict[str, Any]:
    r = c.post(BASE, json={"goal": "Summarise topic X", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_workflow_runs_to_success_with_checkpoints(authed_client: TestClient, runtime: StubRuntime,
                                                   wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client)
    assert wf["id"] == wf["run_id"] and wf["status"] in {"queued", "running", "succeeded"}
    done = wait(wf["id"])
    assert done["status"] == "succeeded" and done["phase"] == "done" and done["step_count"] == 5
    assert done["simulated"] is True  # stub output must be flagged
    assert done["result"]["answer"] == "supervisor done" and done["result"]["model_output_is_untrusted"] is True
    assert [s["agent"] for s in done["plan"]] == ["researcher", "data_analyst"]
    cps = authed_client.get(f"{BASE}/{wf['id']}/checkpoints").json()
    assert [c["node"] for c in cps] == ["plan", "delegate", "collect", "evaluate", "synthesize"]
    assert [c["seq"] for c in cps] == [1, 2, 3, 4, 5] and done["checkpoint_count"] == 5
    assert "state" not in cps[0] and cps[-1]["state_summary"]["final_status"] == "succeeded"
    # the task engine owns the lifecycle: the underlying task is a normal agent.workflow task, succeeded
    t = authed_client.get(f"/api/v1/tasks/{done['task_id']}").json()
    assert t["kind"] == "agent.workflow" and t["status"] == "succeeded"
    # dependency outputs reach workers only as untrusted data context
    ctx_b = next(c for a, _, c in runtime.calls if a == "data_analyst")
    assert ctx_b["untrusted_dependency_outputs"] == {"a": "researcher done"}


def test_step_cap_limit_exceeded(authed_client: TestClient, runtime: StubRuntime,
                                 wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client, limits={"max_steps": 3})
    done = wait(wf["id"])
    assert done["status"] == "limit_exceeded" and done["step_count"] <= 3
    assert done["result"]["limit"] == "max_steps"


def test_list_get_and_status_filter(authed_client: TestClient, runtime: StubRuntime,
                                    wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client)
    wait(wf["id"])
    page = authed_client.get(BASE, params={"status": "succeeded"}).json()
    assert [i["id"] for i in page["items"]] == [wf["id"]]
    assert authed_client.get(BASE, params={"status": "failed"}).json()["items"] == []
    assert authed_client.get(f"{BASE}/{uuid.uuid4()}").status_code == 404


def test_validation_and_unavailable(authed_client: TestClient, runtime: StubRuntime) -> None:
    assert authed_client.post(BASE, json={"goal": "x", "agents": ["supervisor"]}).status_code == 422
    assert authed_client.post(BASE, json={"goal": "x", "agents": ["nope"]}).status_code == 422
    assert authed_client.post(BASE, json={"goal": ""}).status_code == 422
    from aurora import registry
    registry.unregister_service("agent_runtime")
    r = authed_client.post(BASE, json={"goal": "x"})
    assert r.status_code == 503  # honest: no runtime => unavailable, never a fabricated run


def test_rbac_and_tenant_isolation(authed_client: TestClient, runtime: StubRuntime, as_user: Callable[..., None],
                                   make_ctx: Callable[..., AuthContext], tenant_b: uuid.UUID,
                                   wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client)
    wait(wf["id"])
    as_user(make_ctx(permissions={"agents:read"}))
    assert authed_client.get(f"{BASE}/{wf['id']}").status_code == 404  # another user's workflow: creator/manager only
    as_user(make_ctx(permissions={"agents:read", "agents:manage"}))
    assert authed_client.get(f"{BASE}/{wf['id']}").status_code == 200
    assert authed_client.post(BASE, json={"goal": "x"}).status_code == 403
    assert authed_client.post(f"{BASE}/{wf['id']}/cancel").status_code == 403
    as_user(make_ctx(permissions={"tasks:read"}))
    assert authed_client.get(BASE).status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{BASE}/{wf['id']}").status_code == 404
    assert authed_client.get(f"{BASE}/{wf['id']}/checkpoints").status_code == 404
    assert authed_client.post(f"{BASE}/{wf['id']}/cancel").status_code == 404
    assert authed_client.get(BASE).json()["items"] == []


def test_idempotency_key_replays(authed_client: TestClient, runtime: StubRuntime,
                                 wait: Callable[..., dict[str, Any]]) -> None:
    h = {"Idempotency-Key": "k-1"}
    a = authed_client.post(BASE, json={"goal": "same"}, headers=h)
    b = authed_client.post(BASE, json={"goal": "same"}, headers=h)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    wait(a.json()["id"])
    assert len(authed_client.get(BASE).json()["items"]) == 1
    assert authed_client.post(BASE, json={"goal": "different"}, headers=h).status_code == 409


def test_failing_worker_does_not_crash_workflow(authed_client: TestClient, runtime: StubRuntime,
                                                wait: Callable[..., dict[str, Any]]) -> None:
    runtime.fail_agents = {"data_analyst"}
    done = wait(start(authed_client)["id"])
    assert done["status"] == "succeeded" and done["result"]["evaluation"]["verdict"] == "partial"
    assert done["result"]["steps"]["b"]["status"] == "failed"


def test_cancel_running_workflow(authed_client: TestClient, runtime: StubRuntime,
                                 wait: Callable[..., dict[str, Any]]) -> None:
    runtime.block = threading.Event()
    wf = start(authed_client)
    assert runtime.entered.wait(10)
    r = authed_client.post(f"{BASE}/{wf['id']}/cancel")
    assert r.status_code == 200
    done = wait(wf["id"], {"cancelled"})
    assert done["finished_at"] is not None and runtime.cancel_seen
    assert authed_client.post(f"{BASE}/{wf['id']}/cancel").status_code == 409  # already terminal
    runtime.block.set()


def test_plan_approval_interrupt_bound_single_use_no_self_approval(
        authed_client: TestClient, runtime: StubRuntime, as_user: Callable[..., None],
        owner_ctx: AuthContext, make_ctx: Callable[..., AuthContext], wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client, require_plan_approval=True)
    w = wait(wf["id"], {"waiting_approval"})
    aid = w["pending_approval_id"]
    assert aid and w["phase"] == "plan" and [c["node"] for c in authed_client.get(
        f"{BASE}/{wf['id']}/checkpoints").json()] == ["plan"]
    assert [a for a, _, _ in runtime.calls] == ["planning"]  # nothing delegated before approval
    # not approved yet -> resume refused
    assert authed_client.post(f"{BASE}/{wf['id']}/resume", json={"approval_id": aid}).status_code == 409
    # a different approval id is refused (bound to the exact interrupt)
    assert authed_client.post(f"{BASE}/{wf['id']}/resume", json={"approval_id": str(uuid.uuid4())}).status_code == 403
    # self-approval: the owner decides their own request, the workflow refuses to resume on it
    assert authed_client.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"}).status_code == 200
    r = authed_client.post(f"{BASE}/{wf['id']}/resume", json={"approval_id": aid})
    assert r.status_code == 403
    # a fresh workflow approved by a DIFFERENT user resumes and finishes
    wf2 = start(authed_client, goal="second", require_plan_approval=True)
    aid2 = wait(wf2["id"], {"waiting_approval"})["pending_approval_id"]
    as_user(make_ctx(["owner"]))  # another user, same tenant
    assert authed_client.post(f"/api/v1/security/approvals/{aid2}/decide", json={"decision": "approve"}).status_code == 200
    as_user(owner_ctx)
    r = authed_client.post(f"{BASE}/{wf2['id']}/resume", json={"approval_id": aid2})
    assert r.status_code == 200, r.text
    done = wait(wf2["id"])
    assert done["status"] == "succeeded" and done["pending_approval_id"] is None
    cps = [c["node"] for c in authed_client.get(f"{BASE}/{wf2['id']}/checkpoints").json()]
    assert cps == ["plan", "approve", "delegate", "collect", "evaluate", "synthesize"]
    ap = authed_client.get(f"/api/v1/security/approvals/{aid2}").json()
    assert ap["status"] == "consumed"  # single use
    assert [a for a, _, _ in runtime.calls].count("planning") == 2  # one plan per workflow; resume did NOT re-plan
    assert authed_client.post(f"{BASE}/{wf2['id']}/resume", json={"approval_id": aid2}).status_code == 409


def test_cancel_while_waiting_for_approval(authed_client: TestClient, runtime: StubRuntime,
                                           wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client, require_plan_approval=True)
    wait(wf["id"], {"waiting_approval"})
    r = authed_client.post(f"{BASE}/{wf['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert r.json()["pending_approval_id"] is None


def test_audit_events_for_mutations(authed_client: TestClient, runtime: StubRuntime,
                                    wait: Callable[..., dict[str, Any]]) -> None:
    wf = start(authed_client)
    wait(wf["id"])
    r = authed_client.get("/api/v1/audit/events", params={"limit": 200})
    if r.status_code == 200:
        body = r.json()
        actions = {e["action"] for e in (body["items"] if isinstance(body, dict) else body)}
        assert "agents.workflow.create" in actions
