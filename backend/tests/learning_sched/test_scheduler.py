"""learning_sched API + scheduler tests. Local stub task kinds only; the real DbWorkflowEngine executes them."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from aurora.contracts.common import Maturity
from aurora.learning_sched import scheduler as sched_mod
from aurora.learning_sched.models import LearningJob, LearningJobRun
from aurora.tasks import kinds

B = "/api/v1/learning"
CALLS: list[dict[str, Any]] = []


def _ok(ctx, task, inp, emit):  # noqa: ANN001, ANN202
    CALLS.append(inp)
    return {"echo": inp, "simulated": False}


def _boom(ctx, task, inp, emit):  # noqa: ANN001, ANN202
    raise RuntimeError("stub failure")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """File-backed SQLite (WAL): the task engine's worker threads need real connections (as in tests/tasks)."""
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'sched.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@pytest.fixture(autouse=True)
def stub_kinds(app) -> Iterator[None]:  # noqa: ANN001
    CALLS.clear()
    for name, fn in (("learning.stub_ok", _ok), ("learning.stub_fail", _boom)):
        kinds.register_task_kind(kinds.TaskKind(kind=name, handler=fn, description="stub", input_schema={},
                                                maturity=Maturity.implemented))
    yield
    kinds.unregister_task_kind("learning.stub_ok")
    kinds.unregister_task_kind("learning.stub_fail")


@pytest.fixture
def c(authed_client):  # noqa: ANN001, ANN201
    return authed_client


def mk(c, **kw: Any) -> dict[str, Any]:  # noqa: ANN001
    body = {"name": "j", "workflow": "learning.stub_ok", "cadence": "interval", "interval_minutes": 10, **kw}
    r = c.post(f"{B}/jobs", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def wait_run(c, job_id: str, want: set[str], timeout: float = 15.0) -> dict[str, Any]:  # noqa: ANN001
    end = time.time() + timeout
    while time.time() < end:
        items = c.get(f"{B}/jobs/{job_id}/runs").json()["items"]
        done = [r for r in items if r["status"] in want]
        if done:
            return done[0]
        time.sleep(0.1)
    raise AssertionError(f"no run reached {want}: {c.get(f'{B}/jobs/{job_id}/runs').json()}")


def test_workflows_report_availability(c) -> None:  # noqa: ANN001
    wfs = {w["key"]: w for w in c.get(f"{B}/workflows").json()}
    assert {"daily.source_scan", "weekly.consolidation", "monthly.benchmark"} <= set(wfs)
    assert all(w["available"] for k, w in wfs.items() if k.split(".")[0] in ("daily", "weekly", "monthly")), wfs


def test_unavailable_workflow_is_refused_at_create(c) -> None:  # noqa: ANN001
    from aurora import registry
    from aurora.contracts.protocols import PLUGIN_LEARNING_WORKFLOW, LearningWorkflowSpec
    registry.register_plugin(PLUGIN_LEARNING_WORKFLOW, "x.missing", LearningWorkflowSpec(
        key="x.missing", label="m", cadence_hint="daily", task_kind="x.not_registered", description="d"))
    try:
        r = c.post(f"{B}/jobs", json={"name": "m", "workflow": "x.missing", "cadence": "manual"})
        assert r.status_code == 503, r.text
    finally:
        registry.unregister_plugin(PLUGIN_LEARNING_WORKFLOW, "x.missing")


@pytest.mark.parametrize("wf", ["daily.source_scan", "daily.report", "weekly.report", "monthly.report",
                                "weekly.consolidation"])
def test_builtin_workflows_run_through_real_task_engine(c, wf: str) -> None:  # noqa: ANN001
    j = mk(c, workflow=wf, cadence="manual")
    assert c.post(f"{B}/jobs/{j['id']}/run-now").status_code == 202
    done = wait_run(c, j["id"], {"succeeded", "failed"})
    assert done["status"] == "succeeded", done
    if wf.endswith("report"):
        assert done["result"]["report_id"]
    if wf == "daily.source_scan":
        assert done["result"]["external_fetch"] is False


def test_monthly_benchmark_runs_real_suites(c) -> None:  # noqa: ANN001
    j = mk(c, workflow="monthly.benchmark", cadence="manual", params={"limit_items": 1})
    c.post(f"{B}/jobs/{j['id']}/run-now")
    done = wait_run(c, j["id"], {"succeeded", "failed"}, timeout=60)
    assert done["status"] == "succeeded", done
    assert done["result"]["state"] == "completed" and done["result"]["executed"] >= 1


def test_interrupted_task_does_not_wedge_job(c, app, session_factory) -> None:  # noqa: ANN001
    from aurora.tasks.models import TasksTask
    j = mk(c, failure_policy={"max_retries": 0, "backoff_seconds": 0, "pause_after_consecutive_failures": 9})
    run = c.post(f"{B}/jobs/{j['id']}/run-now").json()
    wait_run(c, j["id"], {"succeeded"})
    with session_factory() as s:  # simulate: process died while the task ran
        s.get(LearningJobRun, uuid.UUID(run["id"])).status = "running"
        s.get(TasksTask, uuid.UUID(run["task_id"])).status = "interrupted"
        s.commit()
    assert app.state.learning_scheduler.tick().reconciled == 1
    assert c.get(f"{B}/jobs/{j['id']}/runs").json()["items"][0]["status"] == "failed"


def test_pause_cancels_scheduled_retry_and_tick_skips_it(c, app, session_factory) -> None:  # noqa: ANN001
    j = mk(c)
    jid = uuid.UUID(j["id"])
    with session_factory() as s:
        r = LearningJobRun(tenant_id=s.get(LearningJob, jid).tenant_id, job_id=jid, job_name="j", status="scheduled",
                           trigger="retry", attempt=2, scheduled_for=datetime.now(UTC) - timedelta(minutes=1))
        s.add(r)
        s.commit()
        rid = r.id
    c.post(f"{B}/jobs/{j['id']}/pause")
    with session_factory() as s:
        assert s.get(LearningJobRun, rid).status == "cancelled"
        s.get(LearningJobRun, rid).status = "scheduled"  # even if one slipped through, the tick must not run it
        s.commit()
    assert app.state.learning_scheduler.tick().dispatched == 0
    with session_factory() as s:
        assert s.get(LearningJobRun, rid).status == "cancelled"


def test_crud_pause_resume_delete(c) -> None:  # noqa: ANN001
    j = mk(c)
    assert j["status"] == "active" and j["next_run_at"]
    assert c.get(f"{B}/jobs/{j['id']}").json()["name"] == "j"
    p = c.post(f"{B}/jobs/{j['id']}/pause").json()
    assert p["status"] == "paused" and p["next_run_at"] is None
    r = c.post(f"{B}/jobs/{j['id']}/resume").json()
    assert r["status"] == "active" and r["next_run_at"]
    u = c.patch(f"{B}/jobs/{j['id']}", json={"name": "renamed", "cadence": "daily", "hour_utc": 5}).json()
    assert u["name"] == "renamed" and u["cadence"] == "daily"
    assert c.delete(f"{B}/jobs/{j['id']}").status_code == 204
    assert c.get(f"{B}/jobs/{j['id']}").status_code == 404
    assert c.get(f"{B}/jobs").json() == []


def test_validation(c) -> None:  # noqa: ANN001
    assert c.post(f"{B}/jobs", json={"name": "x", "workflow": "nope.nothing"}).status_code == 422
    assert c.post(f"{B}/jobs", json={"name": "x", "workflow": "learning.stub_ok", "cadence": "interval"}).status_code == 422
    assert c.get(f"{B}/runs", params={"status": "bogus"}).status_code == 422
    assert c.get(f"{B}/jobs/{uuid.uuid4()}").status_code == 404


def test_run_now_goes_through_task_engine(c) -> None:  # noqa: ANN001
    j = mk(c, params={"x": 1})
    r = c.post(f"{B}/jobs/{j['id']}/run-now")
    assert r.status_code == 202, r.text
    assert r.json()["task_id"]
    done = wait_run(c, j["id"], {"succeeded"})
    assert done["result"]["echo"] == {"x": 1}
    t = c.get(f"/api/v1/tasks/{done['task_id']}").json()
    assert t["kind"] == "learning.stub_ok" and t["status"] == "succeeded"
    assert c.get(f"{B}/jobs/{j['id']}").json()["last_status"] == "succeeded"
    assert c.get(f"{B}/runs", params={"status": "succeeded"}).json()["items"]


def test_tick_fires_due_job_and_persists_next_run(c, app, session_factory) -> None:  # noqa: ANN001
    j = mk(c)
    jid = uuid.UUID(j["id"])
    with session_factory() as s:  # simulate "process was down": next_run_at in the past
        row = s.get(LearningJob, jid)
        row.next_run_at = datetime.now(UTC) - timedelta(hours=3)
        s.commit()
    assert c.get(f"{B}/scheduler").json()["jobs_due"] == 1
    res = app.state.learning_scheduler.tick()  # a fresh Scheduler object would behave identically: state is in DB
    assert res.triggered == 1 and res.dispatched == 1 and res.errors == 0
    wait_run(c, j["id"], {"succeeded"})
    after = c.get(f"{B}/jobs/{j['id']}").json()
    assert datetime.fromisoformat(after["next_run_at"]) > datetime.now(UTC)  # missed windows coalesce into ONE run
    assert len(c.get(f"{B}/jobs/{j['id']}/runs").json()["items"]) == 1
    st = c.get(f"{B}/scheduler").json()
    assert st["last_tick_at"] and st["resumable"] and st["jobs_due"] == 0


def test_paused_job_not_fired(c, app, session_factory) -> None:  # noqa: ANN001
    j = mk(c)
    c.post(f"{B}/jobs/{j['id']}/pause")
    with session_factory() as s:
        s.get(LearningJob, uuid.UUID(j["id"])).next_run_at = datetime.now(UTC) - timedelta(hours=1)
        s.commit()
    assert app.state.learning_scheduler.tick().triggered == 0


def test_failure_retry_then_auto_pause(c, app, session_factory) -> None:  # noqa: ANN001
    j = mk(c, workflow="learning.stub_fail",
           failure_policy={"max_retries": 1, "backoff_seconds": 0, "pause_after_consecutive_failures": 1})
    c.post(f"{B}/jobs/{j['id']}/run-now")
    wait_run(c, j["id"], {"failed"})
    sched = app.state.learning_scheduler
    sched.tick()  # reconciles the failure; retry run is scheduled (attempt 2) and dispatched
    deadline = time.time() + 15
    while time.time() < deadline:
        sched.tick()
        runs = c.get(f"{B}/jobs/{j['id']}/runs").json()["items"]
        if sum(r["status"] == "failed" for r in runs) == 2:
            break
        time.sleep(0.1)
    runs = c.get(f"{B}/jobs/{j['id']}/runs").json()["items"]
    assert sorted(r["attempt"] for r in runs) == [1, 2] and all(r["status"] == "failed" for r in runs)
    assert all("stub failure" in (r["error"] or "") for r in runs)
    sched.tick()
    job = c.get(f"{B}/jobs/{j['id']}").json()
    assert job["status"] == "paused" and job["consecutive_failures"] == 1 and job["last_status"] == "failed"
    assert len(c.get(f"{B}/jobs/{j['id']}/runs").json()["items"]) == 2  # no retry beyond max_retries


def test_max_runs_per_day_skips_honestly(c) -> None:  # noqa: ANN001
    j = mk(c, budget={"max_runs_per_day": 1})
    assert c.post(f"{B}/jobs/{j['id']}/run-now").status_code == 202
    wait_run(c, j["id"], {"succeeded"})
    r2 = c.post(f"{B}/jobs/{j['id']}/run-now").json()
    assert r2["status"] == "skipped_budget" and "max_runs_per_day" in r2["error"] and r2["task_id"] is None
    assert len(CALLS) == 1  # the skipped run never executed anything


def test_tenant_budget_exhausted_skips(c, make_ctx, session_factory) -> None:  # noqa: ANN001
    from aurora.budgets.models import Budget
    j = mk(c)
    with session_factory() as s:
        s.add(Budget(tenant_id=make_ctx().tenant_id, scope="tenant", period="lifetime", max_cost_usd=1.0,
                     hard_limit=True, used_cost_usd=5.0, window_start=datetime.now(UTC)))
        s.commit()
    r = c.post(f"{B}/jobs/{j['id']}/run-now").json()
    assert r["status"] == "skipped_budget" and "budget" in r["error"]


def test_stop_skips_run(c, monkeypatch) -> None:  # noqa: ANN001
    from aurora.tasks import gates
    monkeypatch.setattr(gates, "is_stopped", lambda db, ctx: True)
    j = mk(c)
    r = c.post(f"{B}/jobs/{j['id']}/run-now").json()
    assert r["status"] == "skipped_stopped" and r["task_id"] is None and not CALLS


def test_interrupted_dispatch_is_recovered(c, app, session_factory, make_ctx) -> None:  # noqa: ANN001
    j = mk(c)
    old = datetime.now(UTC) - timedelta(minutes=30)
    with session_factory() as s:
        row = s.get(LearningJob, uuid.UUID(j["id"]))
        s.add(LearningJobRun(tenant_id=row.tenant_id, job_id=row.id, job_name=row.name, status="running",
                             scheduled_for=old, started_at=old, task_id=None))
        s.commit()
    app.state.learning_scheduler.tick()
    runs = c.get(f"{B}/jobs/{j['id']}/runs").json()["items"]
    failed = [r for r in runs if r["status"] == "failed"]
    assert failed and "interrupted" in failed[0]["error"]
    assert any(r["status"] == "scheduled" and r["attempt"] == 2 for r in runs)  # retry queued per failure policy


def test_tenant_isolation(c, as_user, make_ctx, tenant_b) -> None:  # noqa: ANN001
    j = mk(c)
    c.post(f"{B}/jobs/{j['id']}/run-now")
    wait_run(c, j["id"], {"succeeded"})
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert c.get(f"{B}/jobs").json() == []
    assert c.get(f"{B}/jobs/{j['id']}").status_code == 404
    assert c.get(f"{B}/jobs/{j['id']}/runs").status_code == 404
    assert c.post(f"{B}/jobs/{j['id']}/run-now").status_code == 404
    assert c.delete(f"{B}/jobs/{j['id']}").status_code == 404
    assert c.get(f"{B}/runs").json()["items"] == []


def test_rbac(c, as_user, make_ctx) -> None:  # noqa: ANN001
    j = mk(c)
    ro = make_ctx(permissions={"learning:read"})
    as_user(ro)
    assert c.get(f"{B}/jobs").status_code == 200
    assert c.post(f"{B}/jobs", json={"name": "x", "workflow": "learning.stub_ok", "cadence": "manual"}).status_code == 403
    assert c.post(f"{B}/jobs/{j['id']}/run-now").status_code == 403
    assert c.post(f"{B}/jobs/{j['id']}/pause").status_code == 403
    as_user(make_ctx(permissions={"learning:manage"}))  # lacks tasks:create: cannot create a job that submits tasks
    assert c.post(f"{B}/jobs", json={"name": "x", "workflow": "learning.stub_ok", "cadence": "manual"}).status_code == 403
    as_user(None)
    assert c.get(f"{B}/jobs").status_code == 401


def test_mutations_are_audited(c, session_factory) -> None:  # noqa: ANN001
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select
    j = mk(c)
    c.post(f"{B}/jobs/{j['id']}/pause")
    c.delete(f"{B}/jobs/{j['id']}")
    with session_factory() as s:
        acts = {a for a in s.execute(select(AuditEvent.action)).scalars()}
    assert {"learning.job.create", "learning.job.pause", "learning.job.delete"} <= acts


def test_scheduler_thread_start_stop(app, client) -> None:  # noqa: ANN001
    s = sched_mod.Scheduler(factory=app.state.session_factory, tick_seconds=0.05)
    s.start()
    assert s.running
    time.sleep(0.2)
    s.stop()
    assert not s.running and s.last_tick_at is not None
