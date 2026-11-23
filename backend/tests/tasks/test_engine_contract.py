"""Engine-agnostic WorkflowEngine contract suite, parametrised over DbWorkflowEngine and an in-memory reference
engine. Any future adapter (Temporal) passes by providing a harness fixture and joining `ENGINES`."""

from __future__ import annotations

import contextlib
import threading
import time
import uuid
from typing import Any

import pytest
from aurora.contracts.tasks import WorkflowEngine
from aurora.tasks.factory import WorkflowEngineUnavailable, create_engine, engine_name

from .conftest import wait_for

DONE = {"succeeded", "failed", "cancelled"}


# --------------------------------------------------------------------------- in-memory reference engine
class MemoryEngine:
    """Minimal reference WorkflowEngine: state in a dict owned by the harness, one thread per run."""

    def __init__(self, store: dict[uuid.UUID, dict[str, Any]]) -> None:
        self.store, self.started, self.stopped_flag = store, False, False
        self._lock = threading.RLock()
        self._cancel: dict[uuid.UUID, str] = {}
        self._active: set[uuid.UUID] = set()
        self.max_workers = 4

    def start(self) -> None:
        if not self.started:
            self.started = True
            self.recover()

    def stop(self, timeout: float = 10.0) -> None:
        self.started = False

    def has_capacity(self) -> bool:
        return len(self._active) < self.max_workers

    def recover(self) -> int:
        n = 0
        with self._lock:
            for tid, r in self.store.items():
                if r["status"] == "running" and tid not in self._active:
                    r["status"] = "interrupted"
                    n += 1
        return n

    def submit(self, task_id: uuid.UUID) -> None:
        self._maybe_run(task_id)

    def resume(self, task_id: uuid.UUID, lease: Any = None) -> None:
        self._maybe_run(task_id)

    def cancel(self, task_id: uuid.UUID) -> None:
        with self._lock:
            if task_id in self._active:
                self._cancel[task_id] = "user"

    def _maybe_run(self, tid: uuid.UUID) -> None:
        with self._lock:
            r = self.store.get(tid)
            if r is None or r["status"] != "queued" or tid in self._active or self.stopped_flag:
                return  # idempotent: unknown / not queued / already active / held by STOP
            r["status"] = "running"
            r["attempt"] += 1
            self._active.add(tid)
        threading.Thread(target=self._run, args=(tid,), daemon=True).start()

    def _run(self, tid: uuid.UUID) -> None:
        r = self.store[tid]
        start = (r["checkpoint"] or {}).get("completed", 0)
        end: str | None = None
        for i in range(start, r["steps"]):
            if self.stopped_flag:
                end = "paused"
            elif self._cancel.get(tid):
                end = "cancelled"
            elif r["fail_at"] == i + 1 and r["attempt"] == 1:
                r["error"], end = "deliberate failure", "failed"
            if end:
                break
            time.sleep(r["step_seconds"])
            r["checkpoint"] = {"completed": i + 1}
        with self._lock:
            if end is None:
                r["result"] = {"resumed_from": start}
            r["status"] = end or "succeeded"
            self._active.discard(tid)
            self._cancel.pop(tid, None)


# --------------------------------------------------------------------------- harnesses
class MemoryHarness:
    def __init__(self) -> None:
        self.store: dict[uuid.UUID, dict[str, Any]] = {}
        self.engine: WorkflowEngine = MemoryEngine(self.store)
        self.engine.start()

    def create(self, steps: int = 1, step_seconds: float = 0, fail_at: int | None = None,
               status: str = "queued", checkpoint: dict[str, Any] | None = None, submit: bool = True) -> str:
        tid = uuid.uuid4()
        self.store[tid] = dict(status=status, steps=steps, step_seconds=step_seconds, fail_at=fail_at, attempt=0 if
                               status == "queued" else 1, checkpoint=checkpoint, error=None, result=None)
        if submit and status == "queued":
            self.engine.submit(tid)
        return str(tid)

    def get(self, tid: str) -> dict[str, Any]:
        r = self.store[uuid.UUID(tid)]
        return {k: r[k] for k in ("status", "checkpoint", "attempt", "error", "result")}

    def wait(self, tid: str, statuses: set[str], timeout: float = 10.0) -> dict[str, Any]:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.get(tid)["status"] in statuses:
                return self.get(tid)
            time.sleep(0.02)
        raise AssertionError(f"{tid} never reached {statuses}: {self.get(tid)}")

    def cancel(self, tid: str) -> None:
        r = self.store[uuid.UUID(tid)]
        if r["status"] == "queued":
            r["status"] = "cancelled"
        self.engine.cancel(uuid.UUID(tid))

    def resume(self, tid: str) -> None:
        r = self.store[uuid.UUID(tid)]
        assert r["status"] in {"paused", "interrupted", "failed"}
        r["status"] = "queued"
        self.engine.resume(uuid.UUID(tid))

    def stop_on(self) -> None:
        self.engine.stopped_flag = True  # type: ignore[attr-defined]

    def stop_off(self) -> None:
        self.engine.stopped_flag = False  # type: ignore[attr-defined]

    def orphan(self, checkpoint: dict[str, Any], steps: int = 3) -> str:
        return self.create(steps=steps, status="running", checkpoint=checkpoint)


class DbHarness:
    API = "/api/v1/tasks"

    def __init__(self, client: Any, engine: Any, session_factory: Any, tenant: uuid.UUID, user: uuid.UUID) -> None:
        self.c, self.engine, self._sf, self._tenant, self._user = client, engine, session_factory, tenant, user

    def create(self, steps: int = 1, step_seconds: float = 0, fail_at: int | None = None,
               status: str = "queued", checkpoint: dict[str, Any] | None = None, submit: bool = True) -> str:
        inp: dict[str, Any] = {"steps": steps, "step_seconds": step_seconds}
        if fail_at:
            inp["fail_at_step"] = fail_at
        r = self.c.post(self.API, json={"kind": "system.noop", "title": "c", "input": inp})
        assert r.status_code == 202, r.text
        return r.json()["id"]

    def get(self, tid: str) -> dict[str, Any]:
        return self.c.get(f"{self.API}/{tid}").json()

    def wait(self, tid: str, statuses: set[str], timeout: float = 15.0) -> dict[str, Any]:
        return wait_for(self.c, tid, statuses, timeout)

    def cancel(self, tid: str) -> None:
        assert self.c.post(f"{self.API}/{tid}/cancel").status_code in (200, 409)

    def resume(self, tid: str) -> None:
        assert self.c.post(f"{self.API}/{tid}/resume").status_code == 200

    def stop_on(self) -> None:
        assert self.c.post("/api/v1/security/stop", json={"scope": "tasks", "reason": "contract"}).status_code == 200

    def stop_off(self) -> None:
        assert self.c.post("/api/v1/security/stop/release").status_code == 200

    def orphan(self, checkpoint: dict[str, Any], steps: int = 3) -> str:
        from aurora.clock import utcnow
        from aurora.tasks.models import TasksTask
        with self._sf() as db:
            t = TasksTask(tenant_id=self._tenant, created_by=self._user, kind="system.noop", title="orphan",
                          status="running", input={"steps": steps, "step_seconds": 0}, attempt=1,
                          started_at=utcnow(), checkpoint=checkpoint,
                          permissions={"roles": ["owner"], "permissions": ["*"]})
            db.add(t)
            db.commit()
            return str(t.id)


@pytest.fixture(params=["db", "memory"])
def h(request: pytest.FixtureRequest) -> Any:
    if request.param == "memory":
        return MemoryHarness()
    return DbHarness(request.getfixturevalue("authed_client"), request.getfixturevalue("engine"),
                     request.getfixturevalue("session_factory"), request.getfixturevalue("tenant_a"),
                     request.getfixturevalue("owner_ctx").user_id)


# --------------------------------------------------------------------------- the contract
def test_engine_satisfies_protocol_surface(h):
    for name in ("start", "stop", "submit", "cancel", "resume", "recover", "has_capacity"):
        assert callable(getattr(h.engine, name))
    assert h.engine.has_capacity() in (True, False)


def test_start_is_idempotent(h):
    h.engine.start()
    h.engine.start()
    assert h.engine.started


def test_submit_runs_to_success(h):
    tid = h.create(steps=2)
    done = h.wait(tid, DONE)
    assert done["status"] == "succeeded" and done["attempt"] == 1


def test_submit_is_idempotent_task_runs_once(h):
    tid = h.create(steps=2, step_seconds=0.05)
    for _ in range(3):
        h.engine.submit(uuid.UUID(tid))
    done = h.wait(tid, DONE)
    assert done["status"] == "succeeded" and done["attempt"] == 1
    h.engine.submit(uuid.UUID(tid))  # terminal: no-op, never re-run
    time.sleep(0.2)
    assert h.get(tid)["attempt"] == 1


def test_cancel_running_then_idempotent_and_unknown_id_safe(h):
    tid = h.create(steps=100, step_seconds=0.05)
    h.wait(tid, {"running"})
    h.cancel(tid)
    assert h.wait(tid, DONE)["status"] == "cancelled"
    h.engine.cancel(uuid.UUID(tid))  # again: no raise
    h.engine.cancel(uuid.uuid4())  # unknown: no raise


def test_failure_then_resume_continues_from_checkpoint(h):
    tid = h.create(steps=4, fail_at=3)
    failed = h.wait(tid, {"failed"})
    assert failed["checkpoint"] == {"completed": 2}
    h.resume(tid)
    done = h.wait(tid, {"succeeded"})
    assert done["attempt"] == 2 and done["result"]["resumed_from"] == 2


def test_resume_of_unknown_or_finished_task_is_a_noop(h):
    h.engine.resume(uuid.uuid4())
    tid = h.create()
    h.wait(tid, DONE)
    h.engine.resume(uuid.UUID(tid))
    time.sleep(0.2)
    assert h.get(tid)["attempt"] == 1


def test_crash_recovery_marks_orphans_interrupted_and_is_idempotent(h):
    tid = h.orphan({"completed": 1})
    assert h.engine.recover() == 1
    assert h.get(tid)["status"] == "interrupted"
    assert h.engine.recover() == 0
    h.resume(tid)
    done = h.wait(tid, {"succeeded"})
    assert done["result"]["resumed_from"] == 1 and done["attempt"] == 2


def test_stop_pauses_running_keeps_checkpoint_and_resumes_after_release(h):
    tid = h.create(steps=100, step_seconds=0.05)
    h.wait(tid, {"running"})
    end = time.monotonic() + 5
    while not h.get(tid)["checkpoint"] and time.monotonic() < end:
        time.sleep(0.05)
    h.stop_on()
    try:
        paused = h.wait(tid, {"paused"})
        assert paused["checkpoint"]
    finally:
        h.stop_off()
    h.resume(tid)
    h.wait(tid, {"running", "succeeded"})
    h.cancel(tid)
    assert h.wait(tid, DONE)["status"] in {"cancelled", "succeeded"}


def test_stop_holds_queued_work_until_release(h):
    h.stop_on()
    try:
        tid = None
        with contextlib.suppress(AssertionError):  # DB engine: the service refuses submit under STOP (423) - also a valid hold
            tid = h.create(steps=1)
        if tid is not None:
            time.sleep(0.3)
            assert h.get(tid)["status"] == "queued"
    finally:
        h.stop_off()
    if tid is not None:
        h.engine.submit(uuid.UUID(tid))
        assert h.wait(tid, {"succeeded"})["status"] == "succeeded"


# --------------------------------------------------------------------------- factory
def test_factory_defaults_to_db(monkeypatch, session_factory):
    monkeypatch.delenv("AURORA_WORKFLOW_ENGINE", raising=False)
    from aurora.tasks.engine import DbWorkflowEngine
    assert isinstance(create_engine(session_factory), DbWorkflowEngine)


def test_factory_temporal_raises_never_falls_back(monkeypatch, session_factory):
    monkeypatch.setenv("AURORA_WORKFLOW_ENGINE", "temporal")
    with pytest.raises(WorkflowEngineUnavailable, match="not implemented"):
        create_engine(session_factory)


def test_factory_unknown_engine_raises(monkeypatch, session_factory):
    monkeypatch.setenv("AURORA_WORKFLOW_ENGINE", "celery")
    with pytest.raises(WorkflowEngineUnavailable, match="Unknown"):
        create_engine(session_factory)


def test_factory_prefers_settings_attribute(monkeypatch):
    monkeypatch.setenv("AURORA_WORKFLOW_ENGINE", "db")

    class S:
        workflow_engine = "Temporal"
    assert engine_name(S()) == "temporal"
