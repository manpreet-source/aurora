"""experiments API tests. Executors are local stubs doing real seeded numpy computations; real task engine, SQLite."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from aurora import registry
from aurora.contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR, SERVICE_SIMULATION
from aurora.contracts.sim_core import SimDomainResult
from aurora.experiments import executors, task_kinds
from aurora.tasks import kinds as task_registry
from fastapi.testclient import TestClient

B = "/api/v1/experiments"
STATE = {"drift": 0.0}


def mean_exec(experiment: dict, config: dict, seed: int, check: Callable[[], None]) -> dict:  # noqa: ANN401
    check()
    x = np.random.default_rng(seed).normal(config.get("mu", 0.0), 1.0, int(config.get("n", 100)))
    return {"results": {"mean": float(x.mean()) + STATE["drift"], "n": int(x.size)}, "simulated": False}


def boom_exec(experiment: dict, config: dict, seed: int, check: Callable[[], None]) -> dict:  # noqa: ANN401
    raise RuntimeError("executor exploded")


@pytest.fixture(autouse=True)
def plugins() -> Iterator[None]:
    spec = task_kinds.KINDS[0]
    task_registry.register_task_kind(task_registry.TaskKind(
        kind=spec.kind, handler=spec.handler, description=spec.description, input_schema=spec.input_schema,
        risk_level=spec.risk_level, input_model=spec.input_model))
    STATE["drift"] = 0.0
    registry.register_plugin(PLUGIN_EXPERIMENT_EXECUTOR, "stub_mean", mean_exec)
    registry.register_plugin(PLUGIN_EXPERIMENT_EXECUTOR, "stub_boom", boom_exec)
    yield
    registry.unregister_plugin(PLUGIN_EXPERIMENT_EXECUTOR, "stub_mean")
    registry.unregister_plugin(PLUGIN_EXPERIMENT_EXECUTOR, "stub_boom")
    registry.unregister_service(SERVICE_SIMULATION)


def new_exp(c: TestClient, **kw: Any) -> dict:
    body = {"title": "Mean test", "question": "Is the mean 0?", "hypothesis": "mean ~ 0", "executor": "stub_mean",
            "config": {"mu": 0.0, "n": 200}, "metrics": ["mean"], **kw}
    r = c.post(B, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def wait_run(c: TestClient, run_id: str, expect: str = "succeeded") -> dict:
    out: dict = {}
    for _ in range(400):
        out = c.get(f"{B}/runs/{run_id}").json()
        if out["state"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.05)
    assert out["state"] == expect, out
    return out


def run(c: TestClient, eid: str, seed: int = 1, expect: str = "succeeded") -> dict:
    r = c.post(f"{B}/{eid}/runs", json={"seed": seed})
    assert r.status_code == 202, r.text
    assert r.json()["state"] == "queued" and r.json()["results"] == {}
    return wait_run(c, r.json()["id"], expect)


def test_create_get_list_patch_draft(authed_client: TestClient) -> None:
    e = new_exp(authed_client)
    assert e["status"] == "draft" and e["run_count"] == 0 and e["reproducible"] is None
    assert authed_client.get(f"{B}/{e['id']}").json()["title"] == "Mean test"
    assert authed_client.get(B, params={"q": "mean"}).json()["items"][0]["id"] == e["id"]
    assert authed_client.get(B, params={"status": "completed"}).json()["items"] == []
    r = authed_client.patch(f"{B}/{e['id']}", json={"hypothesis": "mean ~ 0.1", "limitations": "tiny sample"})
    assert r.status_code == 200 and r.json()["hypothesis"] == "mean ~ 0.1"


def test_run_results_come_from_executor_with_repro_info(authed_client: TestClient) -> None:
    e = new_exp(authed_client)
    r = run(authed_client, e["id"], seed=7)
    expected = float(np.random.default_rng(7).normal(0.0, 1.0, 200).mean())
    assert r["results"]["mean"] == pytest.approx(expected)
    assert r["repro"]["seed"] == 7 and len(r["repro"]["env_hash"]) == 64 and r["repro"]["packages"]
    assert r["repro"]["config_hash"] == executors.config_hash(r["config"])
    assert r["simulated"] is False
    got = authed_client.get(f"{B}/{e['id']}").json()
    assert got["status"] == "running" and got["run_count"] == 1
    assert len(authed_client.get(f"{B}/{e['id']}/runs").json()) == 1
    # editing after a run started is refused
    assert authed_client.patch(f"{B}/{e['id']}", json={"baseline": "x"}).status_code == 409


def test_manual_and_unregistered_executors_are_honest(authed_client: TestClient) -> None:
    m = new_exp(authed_client, executor="manual")
    assert authed_client.post(f"{B}/{m['id']}/runs", json={}).status_code == 409
    u = new_exp(authed_client, executor="benchmark")
    r = authed_client.post(f"{B}/{u['id']}/runs", json={})
    assert r.status_code == 503 and "not registered" in r.text
    assert authed_client.get(f"{B}/{u['id']}/runs").json() == []


def test_failed_run_records_error_and_experiment_failed(authed_client: TestClient) -> None:
    e = new_exp(authed_client, executor="stub_boom")
    r = run(authed_client, e["id"], expect="failed")
    assert "executor exploded" in r["error"] and r["results"] == {} and r["repro"] is None
    assert authed_client.get(f"{B}/{e['id']}").json()["status"] == "failed"
    p = authed_client.get(f"{B}/progress").json()
    assert p["failed"] == 1 and p["ongoing"] == 0


def test_complete_requires_limitations_and_is_immutable(authed_client: TestClient) -> None:
    e = new_exp(authed_client)
    r1 = run(authed_client, e["id"])
    url = f"{B}/{e['id']}/complete"
    assert authed_client.post(url, json={"conclusion": "c", "based_on_run_ids": [r1["id"]]}).status_code == 422
    assert authed_client.post(url, json={"conclusion": "c", "limitations": "l",
                                         "based_on_run_ids": [str(uuid.uuid4())]}).status_code == 422
    r = authed_client.post(url, json={"conclusion": "mean near zero", "limitations": "one seed", "based_on_run_ids": [r1["id"]]})
    assert r.status_code == 200 and r.json()["status"] == "completed" and r.json()["completed_at"]
    assert authed_client.patch(f"{B}/{e['id']}", json={"title": "x"}).status_code == 409
    assert authed_client.post(f"{B}/{e['id']}/runs", json={}).status_code == 409
    assert authed_client.post(url, json={"conclusion": "c", "limitations": "l", "based_on_run_ids": [r1["id"]]}).status_code == 409
    assert authed_client.get(f"{B}/progress").json()["completed"] == 1


def test_reproduction_true_then_false_when_results_drift(authed_client: TestClient) -> None:
    e = new_exp(authed_client)
    orig = run(authed_client, e["id"], seed=3)
    r = authed_client.post(f"{B}/{e['id']}/reproduce")
    assert r.status_code == 202 and r.json()["original_run_id"] == orig["id"]
    rep = wait_run(authed_client, r.json()["new_run_id"])
    assert rep["reproduction_of"] == orig["id"] and rep["seed"] == 3 and rep["config"] == orig["config"]
    chk = authed_client.get(f"{B}/runs/{orig['id']}/reproduction").json()
    assert chk["reproducible"] is True and chk["same_env_hash"] is True and chk["metric_diffs"]["mean"] == 0.0
    assert authed_client.get(f"{B}/runs/{rep['id']}/reproduction").json()["reproduction_run_id"] == rep["id"]
    assert authed_client.get(f"{B}/{e['id']}").json()["reproducible"] is True
    p = authed_client.get(f"{B}/progress").json()
    assert p["reproducible"] == 1 and p["not_yet_reproduced"] == 0
    STATE["drift"] = 0.5  # the "same" code now measures something different -> not reproducible
    r2 = authed_client.post(f"{B}/{e['id']}/reproduce").json()
    wait_run(authed_client, r2["new_run_id"])
    chk2 = authed_client.get(f"{B}/runs/{r2['new_run_id']}/reproduction").json()
    assert chk2["reproducible"] is False and chk2["metric_diffs"]["mean"] == pytest.approx(0.5)
    assert authed_client.get(f"{B}/{e['id']}").json()["reproducible"] is False


def test_reproduce_without_succeeded_run_conflicts(authed_client: TestClient) -> None:
    e = new_exp(authed_client)
    assert authed_client.post(f"{B}/{e['id']}/reproduce").status_code == 409
    assert authed_client.get(f"{B}/runs/{uuid.uuid4()}").status_code == 404


def test_datasets_versions_immutable_and_linked(authed_client: TestClient) -> None:
    d = authed_client.post(f"{B}/datasets", json={"name": "ds", "license": "CC0", "source": "local"})
    assert d.status_code == 201 and d.json()["latest_version"] == 0
    did = d.json()["id"]
    assert authed_client.post(f"{B}/datasets", json={"name": "ds", "license": "x", "source": "y"}).status_code == 409
    v1 = authed_client.post(f"{B}/datasets/{did}/versions", json={"content_ref": "datasets/a.csv", "sha256": "a" * 64,
                                                                  "row_count": 3})
    v2 = authed_client.post(f"{B}/datasets/{did}/versions", json={"content_ref": "datasets/b.csv"})
    assert (v1.status_code, v1.json()["version"], v2.json()["version"]) == (201, 1, 2)
    assert [v["version"] for v in authed_client.get(f"{B}/datasets/{did}/versions").json()] == [2, 1]
    assert authed_client.get(f"{B}/datasets").json()[0]["latest_version"] == 2
    for bad in ("../etc/passwd", "/etc/passwd"):
        assert authed_client.post(f"{B}/datasets/{did}/versions", json={"content_ref": bad}).status_code == 422
    assert authed_client.post(f"{B}/datasets/{did}/versions", json={"content_ref": "x", "sha256": "zz"}).status_code == 422
    assert authed_client.patch(f"{B}/datasets/{did}/versions/{v1.json()['id']}", json={}).status_code in (404, 405)
    e = new_exp(authed_client, dataset_version_id=v1.json()["id"])
    assert e["dataset_version_id"] == v1.json()["id"]
    assert authed_client.post(B, json={"title": "t", "question": "q", "hypothesis": "h",
                                       "dataset_version_id": str(uuid.uuid4())}).status_code == 422
    r = run(authed_client, e["id"])
    assert r["repro"]["dataset_version_id"] == v1.json()["id"]


def test_simulation_executor_real_call_and_unavailable(authed_client: TestClient) -> None:
    registry.unregister_service(SERVICE_SIMULATION)  # the app may have registered the real sim_core engine
    e = new_exp(authed_client, executor="simulation", config={"domain": "proj", "params": {"v": 2.0}})
    r = authed_client.post(f"{B}/{e['id']}/runs", json={})
    assert r.status_code == 503 and "simulation_engine" in r.text  # no engine registered -> reported, no fake run

    calls: list[tuple] = []

    def simulate(domain: str, params: dict, seed: int = 0) -> SimDomainResult:
        calls.append((domain, params, seed))
        return SimDomainResult(summary={"range": params["v"] ** 2}, series={"x": [0.0, 1.0]})

    registry.register_service(SERVICE_SIMULATION, SimpleNamespace(simulate=simulate))
    run_out = run(authed_client, e["id"], seed=5)
    assert calls == [("proj", {"v": 2.0}, 5)]
    assert run_out["simulated"] is True and run_out["results"]["summary"]["range"] == 4.0


def test_compare_results_unit() -> None:
    d, ok = executors.compare_results({"a": 1.0, "s": [1, 2]}, {"a": 1.0, "s": [1, 2]})
    assert ok and d == {"a": 0.0, "s": 0.0}
    d, ok = executors.compare_results({"a": 1.0}, {"b": 1.0})
    assert not ok and d == {"a": None, "b": None}
    assert executors.compare_results({}, {})[1] is False  # nothing measured => nothing reproduced


def test_rbac(authed_client: TestClient, make_ctx: Any, as_user: Any) -> None:
    e = new_exp(authed_client)
    as_user(make_ctx(permissions={"experiments:read"}))
    assert authed_client.get(f"{B}/{e['id']}").status_code == 200
    assert authed_client.post(B, json={"title": "t", "question": "q", "hypothesis": "h"}).status_code == 403
    assert authed_client.post(f"{B}/{e['id']}/runs", json={}).status_code == 403
    assert authed_client.post(f"{B}/datasets", json={"name": "d", "license": "l", "source": "s"}).status_code == 403
    as_user(make_ctx(permissions={"experiments:write"}))
    assert authed_client.post(f"{B}/{e['id']}/complete", json={"conclusion": "c", "limitations": "l",
                                                               "based_on_run_ids": [str(uuid.uuid4())]}).status_code == 403
    assert authed_client.get(B).status_code == 403
    as_user(make_ctx(permissions=set()))
    assert authed_client.get(f"{B}/progress").status_code == 403


def test_tenant_isolation(authed_client: TestClient, make_ctx: Any, as_user: Any, tenant_b: uuid.UUID) -> None:
    e = new_exp(authed_client)
    r = run(authed_client, e["id"])
    d = authed_client.post(f"{B}/datasets", json={"name": "ds", "license": "l", "source": "s"}).json()
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert authed_client.get(f"{B}/{e['id']}").status_code == 404
    assert authed_client.get(f"{B}/runs/{r['id']}").status_code == 404
    assert authed_client.get(f"{B}/runs/{r['id']}/reproduction").status_code == 404
    assert authed_client.post(f"{B}/{e['id']}/runs", json={}).status_code == 404
    assert authed_client.get(f"{B}/datasets/{d['id']}/versions").status_code == 404
    assert authed_client.get(B).json()["items"] == [] and authed_client.get(f"{B}/datasets").json() == []
    assert authed_client.get(f"{B}/progress").json()["total"] == 0


def test_mutations_audited_and_progress_counts(authed_client: TestClient, session_factory: Any) -> None:
    e = new_exp(authed_client)
    r = run(authed_client, e["id"])
    authed_client.post(f"{B}/{e['id']}/complete", json={"conclusion": "c", "limitations": "l", "based_on_run_ids": [r["id"]]})
    new_exp(authed_client, title="second")
    p = authed_client.get(f"{B}/progress").json()
    assert (p["total"], p["completed"], p["draft"]) == (2, 1, 1) and len(p["recent"]) == 2
    from aurora.audit.models import AuditEvent
    from sqlalchemy import select
    with session_factory() as db:
        actions = {a for (a,) in db.execute(select(AuditEvent.action)).all()}
    assert {"experiment.create", "experiment.run", "experiment.complete"} <= actions
    assert authed_client.get("/api/v1/system/overview").status_code in (200, 403, 404)
