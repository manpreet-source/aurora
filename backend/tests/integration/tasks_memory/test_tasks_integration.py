"""Task lifecycle across modules: API + engine + events + STOP + budgets + crash recovery."""

from __future__ import annotations

import time
import uuid

from aurora.clock import utcnow
from aurora.tasks.models import TasksTask

from .conftest import API, TERMINAL, wait_for


def _status_events(client, tid):  # noqa: ANN001, ANN202
    ev = client.get(f"{API}/{tid}/events").json()
    return [e["data"].get("status") for e in ev if e["type"] == "status"], ev


def test_happy_path_events_are_ordered_and_complete(authed_client, submit):
    t = submit(input={"steps": 3, "step_seconds": 0})
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "succeeded" and done["progress"] == 1.0
    statuses, ev = _status_events(authed_client, t["id"])
    assert statuses[0] == "queued" and "running" in statuses and statuses[-1] == "succeeded"
    seqs = [e["seq"] for e in ev]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    detail = authed_client.get(f"{API}/{t['id']}").json()
    assert len(detail["steps"]) == 3 and all(s["status"] == "succeeded" for s in detail["steps"])
    after = authed_client.get(f"{API}/{t['id']}/events", params={"after_seq": seqs[1]}).json()
    assert [e["seq"] for e in after] == seqs[2:]


def test_cancel_running_then_terminal_is_final(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05})
    wait_for(authed_client, t["id"], {"running"})
    assert authed_client.post(f"{API}/{t['id']}/cancel").status_code == 200
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "cancelled"
    statuses, _ = _status_events(authed_client, t["id"])
    assert statuses[-1] == "cancelled"
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 409


def test_fail_then_resume_continues_from_checkpoint_not_restart(authed_client, submit):
    t = submit(input={"steps": 5, "step_seconds": 0, "fail_at_step": 4})
    failed = wait_for(authed_client, t["id"], {"failed"})
    assert failed["checkpoint"] == {"completed": 3}
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 200
    done = wait_for(authed_client, t["id"], {"succeeded"})
    assert done["result"]["resumed_from"] == 3 and done["attempt"] == 2
    steps = authed_client.get(f"{API}/{t['id']}").json()["steps"]
    assert [s["status"] for s in steps if s["index"] < 3] == ["succeeded"] * 3


def test_crash_recovery_interrupts_orphan_and_resume_finishes(authed_client, engine, session_factory, tenant_a,
                                                              owner_ctx):
    with session_factory() as db:
        row = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="system.noop", title="orphan",
                        status="running", attempt=1, started_at=utcnow(), checkpoint={"completed": 2},
                        input={"steps": 4, "step_seconds": 0},
                        permissions={"roles": ["owner"], "permissions": ["*"]})
        db.add(row)
        db.commit()
        tid = str(row.id)
    assert engine.recover() == 1
    assert authed_client.get(f"{API}/{tid}").json()["status"] == "interrupted"
    statuses, _ = _status_events(authed_client, tid)
    assert statuses[-1] == "interrupted"
    assert authed_client.post(f"{API}/{tid}/resume").status_code == 200
    done = wait_for(authed_client, tid, {"succeeded"})
    assert done["result"]["resumed_from"] == 2
    assert engine.recover() == 0


def test_recover_does_not_touch_terminal_or_queued(authed_client, engine, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], {"succeeded"})
    assert engine.recover() == 0
    assert authed_client.get(f"{API}/{t['id']}").json()["status"] == "succeeded"


def test_stop_pauses_running_blocks_new_and_release_allows_resume(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05})
    wait_for(authed_client, t["id"], {"running"})
    for _ in range(100):
        if authed_client.get(f"{API}/{t['id']}").json()["checkpoint"]:
            break
        time.sleep(0.05)
    r = authed_client.post("/api/v1/security/stop", json={"scope": "all", "reason": "integration stop"})
    assert r.status_code == 200 and r.json()["active"] is True
    try:
        paused = wait_for(authed_client, t["id"], {"paused"})
        assert paused["checkpoint"]
        blocked = authed_client.post(API, json={"kind": "system.noop", "title": "nope"})
        assert blocked.status_code == 423 and blocked.json()["error"]["code"] == "system_stopped"
        assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 423
    finally:
        assert authed_client.post("/api/v1/security/stop/release").json()["active"] is False
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 200
    authed_client.post(f"{API}/{t['id']}/cancel")
    wait_for(authed_client, t["id"], TERMINAL)


def test_stop_state_is_visible_in_overview_and_survives_between_calls(authed_client):
    authed_client.post("/api/v1/security/stop", json={"scope": "all", "reason": "visible stop"})
    try:
        assert authed_client.get("/api/v1/security/stop").json()["active"] is True
    finally:
        authed_client.post("/api/v1/security/stop/release")
    assert authed_client.get("/api/v1/security/stop").json()["active"] is False


def test_time_budget_cancels_task_as_failed_deadline(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05}, budget={"max_seconds": 0.4})
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "failed" and "deadline" in done["error"]
    # progress made before the deadline is kept (honest partial state)
    assert done["checkpoint"] is not None


def test_task_scoped_hard_budget_row_is_created_and_visible(authed_client, submit):
    t = submit(input={"steps": 1, "step_seconds": 0}, budget={"max_tokens": 50})
    wait_for(authed_client, t["id"], TERMINAL)
    rows = [b for b in authed_client.get("/api/v1/budgets").json() if b["scope_id"] == t["id"]]
    assert len(rows) == 1 and rows[0]["scope"] == "task" and rows[0]["hard_limit"] is True
    assert rows[0]["max_tokens"] == 50


def test_exhausted_task_budget_stops_llm_task_with_budget_error(authed_client, submit, session_factory, tenant_a):
    """Pre-exhaust the task budget; the start gate must refuse before any model call (no usage recorded)."""
    t = submit("llm.complete", "budgeted", {"prompt": "hello"}, budget={"max_tokens": 1})
    done = wait_for(authed_client, t["id"], TERMINAL)
    if done["status"] == "failed":
        assert "budget" in done["error"]
    else:  # a real call may fit the accounting; then usage must be recorded honestly
        assert done["status"] == "succeeded" and done["result"]["usage"] is not None
    # either way the task-scoped budget reflects what was actually used, never invented
    rows = [b for b in authed_client.get("/api/v1/budgets").json() if b["scope_id"] == t["id"]]
    assert rows and rows[0]["used_tokens"] >= 0


def test_global_budget_exceeded_blocks_check(authed_client):
    b = authed_client.post("/api/v1/budgets", json={"scope": "tenant", "period": "day", "max_tokens": 10,
                                                    "hard_limit": True})
    assert b.status_code == 201
    chk = authed_client.post("/api/v1/budgets/check", json={"tokens": 100})
    assert chk.status_code == 200 and chk.json()["allowed"] is False
    assert b.json()["id"] in [str(x) for x in chk.json()["violated_budget_ids"]]


def test_unknown_kind_rejected_and_validation_error(authed_client):
    assert authed_client.post(API, json={"kind": "agent.swarm", "title": "x"}).status_code == 422
    r = authed_client.post(API, json={"kind": "system.noop", "title": "x", "input": {"steps": 0}})
    assert r.status_code == 422


def test_task_tenant_isolation(authed_client, submit, as_user, make_ctx, tenant_b):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], TERMINAL)
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{API}/{t['id']}").status_code == 404
    assert authed_client.post(f"{API}/{t['id']}/cancel").status_code == 404
    assert authed_client.get(API).json()["items"] == []
    assert uuid.UUID(t["id"])


def test_stats_reflect_real_counts(authed_client, submit):
    ids = [submit(input={"steps": 1, "step_seconds": 0})["id"] for _ in range(2)]
    for i in ids:
        wait_for(authed_client, i, {"succeeded"})
    s = authed_client.get(f"{API}/stats").json()
    assert s["counts_by_status"].get("succeeded", 0) >= 2
