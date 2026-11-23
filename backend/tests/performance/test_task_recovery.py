"""Task throughput and crash recovery with the real DB-backed workflow engine."""

from __future__ import annotations

import time
import uuid
from typing import Any

from aurora.clock import utcnow
from aurora.tasks.models import TasksTask
from fastapi.testclient import TestClient

from ._metrics import now, record, scaled
from .conftest import API, Headers, require_ok

TERMINAL = {"succeeded", "failed", "cancelled"}


def _wait_all(client: TestClient, h: Headers, ids: list[str], want: set[str], timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    pending = set(ids)
    last: dict[str, Any] = {}
    while pending and time.monotonic() < deadline:
        for tid in list(pending):
            got = require_ok(client.get(f"{API}/tasks/{tid}", headers=h)).json()
            last[tid] = got
            if got["status"] in want:
                pending.discard(tid)
        if pending:
            time.sleep(0.05)
    assert not pending, f"{len(pending)} tasks did not reach {want}: {[last[t]['status'] for t in list(pending)[:5]]}"
    return last


def test_task_burst_throughput(client, owner):
    n = scaled(60)
    t0 = now()
    ids = [require_ok(client.post(f"{API}/tasks", headers=owner, json={
        "kind": "system.noop", "title": f"burst {i}", "input": {"steps": 2, "step_seconds": 0.0}}), 202).json()["id"]
        for i in range(n)]
    submit_s = now() - t0
    done = _wait_all(client, owner, ids, TERMINAL, timeout=120)
    wall = now() - t0
    statuses = [d["status"] for d in done.values()]
    record("task_burst", {"tasks": n, "submit_s": round(submit_s, 2), "wall_s": round(wall, 2),
                          "tasks_per_s": round(n / wall, 1), "succeeded": statuses.count("succeeded"),
                          "failed": statuses.count("failed")})
    assert statuses.count("succeeded") == n


def test_crash_recovery_many_orphans(client, app, owner, session_factory_for):
    """Simulate a hard crash: N rows left `running` with checkpoints and no owning worker. recover() must mark all
    interrupted; resume must continue from the checkpoint (not restart) and finish."""
    n = scaled(40)
    me = require_ok(client.get(f"{API}/auth/me", headers=owner)).json()
    tenant_id, user_id = uuid.UUID(me["tenant"]["id"]), uuid.UUID(me["user"]["id"])
    ids: list[str] = []
    with session_factory_for() as db:
        for i in range(n):
            t = TasksTask(tenant_id=tenant_id, created_by=user_id, kind="system.noop", title=f"orphan {i}",
                          status="running", input={"steps": 4, "step_seconds": 0}, attempt=1, started_at=utcnow(),
                          checkpoint={"completed": 2}, permissions={"roles": ["owner"], "permissions": ["*"]})
            db.add(t)
            db.flush()
            ids.append(str(t.id))
        db.commit()
    engine = app.state.workflow_engine
    t0 = now()
    recovered = engine.recover()
    recover_s = now() - t0
    assert recovered == n
    assert engine.recover() == 0  # idempotent
    interrupted = _wait_all(client, owner, ids, {"interrupted"}, timeout=30)
    assert all("resume" in d["error"] for d in interrupted.values())
    t0 = now()
    for tid in ids:
        require_ok(client.post(f"{API}/tasks/{tid}/resume", headers=owner))
    done = _wait_all(client, owner, ids, TERMINAL, timeout=120)
    resume_s = now() - t0
    ok = [d for d in done.values() if d["status"] == "succeeded"]
    record("task_crash_recovery", {
        "orphans": n, "recovered": recovered, "recover_call_ms": round(recover_s * 1000, 2),
        "resume_all_to_terminal_s": round(resume_s, 2), "succeeded": len(ok),
        "resumed_from_checkpoint": sum(1 for d in ok if d["result"]["resumed_from"] == 2),
        "attempt_2": sum(1 for d in ok if d["attempt"] == 2)})
    assert len(ok) == n and all(d["result"]["resumed_from"] == 2 for d in ok)
