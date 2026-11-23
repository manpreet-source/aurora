"""Lifecycle: cancel, failure + resume from checkpoint, crash recovery, STOP, deadlines, transitions, claims."""

from __future__ import annotations

import time
import uuid

import pytest
from aurora.clock import utcnow
from aurora.contracts.tasks import TRANSITIONS, TaskStatus
from aurora.errors import Conflict
from aurora.tasks import service
from aurora.tasks.models import TasksTask

from .conftest import TERMINAL, wait_for

API = "/api/v1/tasks"


def test_cancel_running_is_cooperative(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05})
    wait_for(authed_client, t["id"], {"running"})
    r = authed_client.post(f"{API}/{t['id']}/cancel")
    assert r.status_code == 200
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "cancelled" and done["finished_at"]
    assert authed_client.post(f"{API}/{t['id']}/cancel").status_code == 409  # terminal
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 409  # cancelled is final


def test_cancel_queued_is_immediate(authed_client, engine, submit, monkeypatch):
    monkeypatch.setattr(engine, "_claim_next", lambda: None)  # keep it queued
    t = submit()
    r = authed_client.post(f"{API}/{t['id']}/cancel")
    assert r.json()["status"] == "cancelled"


def test_failure_then_resume_uses_checkpoint(authed_client, submit):
    t = submit(input={"steps": 4, "step_seconds": 0, "fail_at_step": 3})
    failed = wait_for(authed_client, t["id"], {"failed"})
    assert "deliberate failure" in failed["error"] and failed["checkpoint"] == {"completed": 2}
    r = authed_client.post(f"{API}/{t['id']}/resume")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    done = wait_for(authed_client, t["id"], {"succeeded"})
    assert done["attempt"] == 2 and done["result"]["resumed_from"] == 2 and done["error"] is None


def test_resume_rejected_for_running_and_succeeded(authed_client, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], {"succeeded"})
    r = authed_client.post(f"{API}/{t['id']}/resume")
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict"


def test_crash_recovery_marks_orphans_interrupted_then_resumable(authed_client, engine, session_factory, tenant_a,
                                                                 owner_ctx):
    with session_factory() as db:
        t = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="system.noop", title="orphan",
                      status="running", input={"steps": 3, "step_seconds": 0}, attempt=1, started_at=utcnow(),
                      checkpoint={"completed": 1},
                      permissions={"roles": ["owner"], "permissions": ["*"]})
        db.add(t)
        db.commit()
        tid = str(t.id)
    assert engine.recover() == 1
    got = authed_client.get(f"{API}/{tid}").json()
    assert got["status"] == "interrupted" and "resume" in got["error"]
    assert authed_client.post(f"{API}/{tid}/resume").status_code == 200
    done = wait_for(authed_client, tid, {"succeeded"})
    assert done["result"]["resumed_from"] == 1 and done["attempt"] == 2
    assert engine.recover() == 0  # idempotent


def test_stop_blocks_submit_pauses_running_and_holds_queue(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05})
    wait_for(authed_client, t["id"], {"running"})
    for _ in range(100):  # let at least one step checkpoint land so the pause has state to keep
        if authed_client.get(f"{API}/{t['id']}").json()["checkpoint"]:
            break
        time.sleep(0.05)
    assert authed_client.post("/api/v1/security/stop", json={"scope": "tasks", "reason": "test stop"}).status_code == 200
    paused = wait_for(authed_client, t["id"], {"paused"})
    assert paused["checkpoint"] is not None
    r = authed_client.post(API, json={"kind": "system.noop", "title": "blocked"})
    assert r.status_code == 423 and r.json()["error"]["code"] == "system_stopped"
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 423
    assert authed_client.post("/api/v1/security/stop/release").status_code == 200
    assert authed_client.post(f"{API}/{t['id']}/cancel").json()["status"] == "cancelled"


def test_stop_holds_queued_task_until_release(authed_client, engine, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], {"succeeded"})
    authed_client.post("/api/v1/security/stop", json={"scope": "tasks", "reason": "hold queue"})
    try:
        # inject a queued row directly (submit itself is refused while stopped)
        with engine._factory() as db:
            old = db.get(TasksTask, uuid.UUID(t["id"]))
            row = TasksTask(tenant_id=old.tenant_id, created_by=old.created_by, kind="system.noop", title="held",
                            status="queued", input={"steps": 1, "step_seconds": 0}, permissions=old.permissions)
            db.add(row)
            db.commit()
            rid = str(row.id)
        engine.submit(row.id)
        time.sleep(1.0)
        assert authed_client.get(f"{API}/{rid}").json()["status"] == "queued"
    finally:
        authed_client.post("/api/v1/security/stop/release")
    engine.submit(row.id)
    wait_for(authed_client, rid, {"succeeded"})


def test_deadline_from_budget_fails_task(authed_client, submit):
    t = submit(input={"steps": 100, "step_seconds": 0.05}, budget={"max_seconds": 0.5})
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "failed" and "deadline" in done["error"]


def test_priority_order_and_exclusive_claim(engine, session_factory, tenant_a, owner_ctx):
    """Dispatcher claims highest priority first; claim is exclusive."""
    engine._halt.set()  # park the background loops; claim manually
    engine._wake.set()
    for th in engine._threads:
        th.join(timeout=5)
    ids = {}
    with session_factory() as db:
        for prio in (1, 9, 5):
            t = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="system.noop", title=f"p{prio}",
                          status="queued", priority=prio, input={}, permissions={"permissions": ["*"]})
            db.add(t)
            db.flush()
            ids[prio] = t.id
        db.commit()
    first = engine._claim_next()
    second = engine._claim_next()
    assert first[0] == ids[9] and second[0] == ids[5]
    # default compute limit is 2 concurrent tasks per tenant: the third stays queued (lease unavailable)
    assert engine._claim_next() is None
    with session_factory() as db:
        assert db.get(TasksTask, ids[9]).status == "running" and db.get(TasksTask, ids[9]).attempt == 1
        assert db.get(TasksTask, ids[1]).status == "queued"


def test_transition_table_enforced_centrally(db, tenant_a, owner_ctx):
    t = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="system.noop", title="x", status="queued",
                  input={}, permissions={})
    db.add(t)
    db.flush()
    with pytest.raises(Conflict):
        service.transition(db, t, TaskStatus.succeeded)  # queued -> succeeded is not allowed
    service.transition(db, t, TaskStatus.running)
    service.transition(db, t, TaskStatus.succeeded, result={"ok": True})
    assert t.progress == 1.0 and t.finished_at is not None
    for to in TaskStatus:
        with pytest.raises(Conflict):
            service.transition(db, t, to)
    assert TRANSITIONS[TaskStatus.succeeded] == frozenset()


def test_compare_and_set_detects_concurrent_change(db, session_factory, tenant_a, owner_ctx):
    t = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="system.noop", title="x", status="queued",
                  input={}, permissions={})
    db.add(t)
    db.commit()
    with session_factory() as other:
        o = other.get(TasksTask, t.id)
        service.transition(other, o, TaskStatus.cancelled)
        other.commit()
    with pytest.raises(Conflict):
        service.transition(db, t, TaskStatus.running)  # stale in-memory status says queued


def test_unknown_kind_at_runtime_is_denied(authed_client, engine, session_factory, tenant_a, owner_ctx):
    with session_factory() as db:
        t = TasksTask(tenant_id=tenant_a, created_by=owner_ctx.user_id, kind="ghost.kind", title="g",
                      status="queued", input={}, permissions={"permissions": ["*"]})
        db.add(t)
        db.commit()
        tid = str(t.id)
    engine.submit(t.id)
    done = wait_for(authed_client, tid, {"failed"})
    assert "denied by default" in done["error"]


def test_execution_identity_is_snapshot_not_escalated(authed_client, session_factory, tenant_a, owner_ctx, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], TERMINAL)
    with session_factory() as db:
        row = db.get(TasksTask, uuid.UUID(t["id"]))
        auth = service.auth_for(row)
    assert auth.user_id == owner_ctx.user_id and auth.tenant_id == tenant_a and auth.can("tasks:create")
    assert row.agents == []


def test_policy_approval_flow_waiting_approval_then_resume(authed_client, submit):
    """No seeded policy allows benchmark.smoke -> the task parks in waiting_approval (not silently run/denied)."""
    t = submit("benchmark.smoke", "needs approval", {"cases": 1})
    w = wait_for(authed_client, t["id"], {"waiting_approval"})
    aid = w["error"].split("approval_id=")[1].split(")")[0]
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 200  # no approval yet -> parks again
    w = wait_for(authed_client, t["id"], {"waiting_approval"})
    aid = w["error"].split("approval_id=")[1].split(")")[0]
    r = authed_client.post(f"/api/v1/security/approvals/{aid}/decide", json={"decision": "approve"})
    assert r.status_code == 200, r.text
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 200
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "succeeded", done["error"]
    assert done["result"]["simulated"] is True


def test_policy_deny_fails_task(authed_client, submit):
    authed_client.post("/api/v1/security/policies", json={
        "name": "deny-noop-test", "action_pattern": "task.run.system.noop", "risk_level": "low",
        "decision": "deny"})
    t = submit(input={"steps": 1, "step_seconds": 0})
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "failed" and "policy_denied" in done["error"]
