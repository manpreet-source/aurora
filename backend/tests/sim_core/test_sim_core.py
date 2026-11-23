from __future__ import annotations

import csv
import io
import time

import numpy as np
import pytest
from aurora.contracts.protocols import SimulationEngine
from aurora.registry import get_service
from aurora.sim_core import engine as eng

from .conftest import scenario_body

B = "/api/v1/simulation"


def mk(c, **over):
    r = c.post(f"{B}/scenarios", json=scenario_body(**over))
    assert r.status_code == 201, r.text
    return r.json()


def test_status_honest(authed_client):
    j = authed_client.get(f"{B}/status").json()
    assert j["mode"] == "simulation" and j["external_engines"] == {"mujoco": "unavailable", "isaac": "unavailable"}
    assert j["domains"] >= 3


def test_scenario_requires_assumptions_and_validation(authed_client):
    for field in ("assumptions", "validation_notes"):
        b = scenario_body()
        del b[field]
        assert authed_client.post(f"{B}/scenarios", json=b).status_code == 422
        assert authed_client.post(f"{B}/scenarios", json=scenario_body(**{field: "too short"})).status_code == 422
    # whitespace padding must not satisfy the minimum
    r = authed_client.post(f"{B}/scenarios", json=scenario_body(assumptions="x" + " " * 30))
    assert r.status_code == 422


def test_scenario_param_validation_and_unknown_domain(authed_client):
    assert authed_client.post(f"{B}/scenarios", json=scenario_body(parameters={"steps": 99999})).status_code == 422
    assert authed_client.post(f"{B}/scenarios", json=scenario_body(parameters={"nope": 1})).status_code == 422
    r = authed_client.post(f"{B}/scenarios", json=scenario_body(domain="no.such"))
    assert r.status_code == 422 and "test.walk" in str(r.json())


def test_validate_endpoint_no_save(authed_client):
    ok = authed_client.post(f"{B}/scenarios/validate", json=scenario_body(parameters={"steps": 5})).json()
    assert ok["valid"] and ok["normalised_parameters"] == {"steps": 5, "sd": 1.0}
    bad = authed_client.post(f"{B}/scenarios/validate", json=scenario_body(parameters={"steps": 0})).json()
    assert not bad["valid"] and bad["errors"]
    assert authed_client.get(f"{B}/scenarios").json()["items"] == []


def test_no_domains_installed_is_unavailable(authed_client, monkeypatch):
    monkeypatch.setattr(eng, "list_plugins", lambda kind: {})
    r = authed_client.post(f"{B}/scenarios", json=scenario_body())
    assert r.status_code == 503
    v = authed_client.post(f"{B}/scenarios/validate", json=scenario_body()).json()
    assert not v["valid"]


def test_scenario_crud_version_and_filters(authed_client):
    s = mk(authed_client)
    assert s["version"] == 1 and s["run_count"] == 0
    mk(authed_client, name="other thing")
    assert len(authed_client.get(f"{B}/scenarios?q=walk").json()["items"]) == 1
    assert len(authed_client.get(f"{B}/scenarios?q=%25").json()["items"]) == 0  # wildcard is escaped
    assert len(authed_client.get(f"{B}/scenarios?domain=test.walk&limit=1").json()["items"]) == 1
    u = authed_client.patch(f"{B}/scenarios/{s['id']}", json={"parameters": {"steps": 30}}).json()
    assert u["version"] == 2 and u["parameters"]["steps"] == 30
    same = authed_client.patch(f"{B}/scenarios/{s['id']}", json={"name": "walk A"}).json()
    assert same["version"] == 2
    assert authed_client.patch(f"{B}/scenarios/{s['id']}", json={"assumptions": "short"}).status_code == 422
    assert authed_client.patch(f"{B}/scenarios/{s['id']}", json={"parameters": {"steps": 0}}).status_code == 422


def test_run_is_seeded_and_reproducible(authed_client):
    s = mk(authed_client)
    r1 = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 7}).json()
    r2 = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 7}).json()
    r3 = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 8}).json()
    assert r1["state"] == "succeeded" and r1["mode"] == "simulation" and r1["assumptions"] == s["assumptions"]
    assert r1["summary"]["final"] == r2["summary"]["final"] != r3["summary"]["final"]
    assert r1["series_keys"] == ["table:top", "t", "x"] or set(r1["series_keys"]) == {"t", "x", "table:top"}
    h = [authed_client.get(f"{B}/runs/{r['id']}/series").json()["result_hash"] for r in (r1, r2, r3)]
    assert h[0] == h[1] != h[2]
    # independent recomputation of the model
    expect = np.cumsum(np.random.default_rng(7).normal(0, 2.0, 20))[-1]
    assert r1["summary"]["final"] == pytest.approx(float(expect))
    assert authed_client.get(f"{B}/scenarios/{s['id']}").json()["run_count"] == 3


def test_run_overrides_validation_and_seed(authed_client):
    s = mk(authed_client)
    r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"overrides": {"steps": 5}}).json()
    assert r["parameters"]["steps"] == 5 and len(authed_client.get(f"{B}/runs/{r['id']}/series").json()["series"]["x"]) == 5
    assert authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"overrides": {"steps": -1}}).status_code == 422
    assert authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"overrides": {"zzz": 1}}).status_code == 422
    assert authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": -1}).status_code == 422
    assert authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 2**40}).status_code == 422
    assert authed_client.get(f"{B}/runs?scenario_id={s['id']}").json()["items"][0]["id"] == r["id"]


def test_failed_run_recorded_honestly_and_unavailable_domain(authed_client):
    s = mk(authed_client, domain="test.boom", parameters={})
    r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={}).json()
    assert r["state"] == "failed" and "non-finite" in r["error"] and r["summary"] == {}
    assert len(authed_client.get(f"{B}/runs?state=failed").json()["items"]) == 1
    d = mk(authed_client, domain="test.down", parameters={})
    assert authed_client.post(f"{B}/scenarios/{d['id']}/runs", json={}).status_code == 503


def test_scenario_delete_keeps_runs(authed_client):
    s = mk(authed_client)
    r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={}).json()
    assert authed_client.delete(f"{B}/scenarios/{s['id']}").status_code == 204
    assert authed_client.get(f"{B}/scenarios/{s['id']}").status_code == 404
    kept = authed_client.get(f"{B}/runs/{r['id']}").json()
    assert kept["assumptions"] == s["assumptions"] and kept["summary"]


def test_compare(authed_client):
    s = mk(authed_client)
    a = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 1}).json()
    b = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 2}).json()
    out = authed_client.post(f"{B}/runs/compare", json={"run_ids": [a["id"], b["id"]]}).json()
    row = {r["key"]: r for r in out["rows"]}["final"]
    assert out["same_scenario"] and row["spread"] == pytest.approx(abs(a["summary"]["final"] - b["summary"]["final"]))
    assert "label" not in {r["key"] for r in out["rows"]}  # non-numeric excluded
    assert any("seeds differ" in n for n in out["notes"])
    s2 = mk(authed_client, name="b")
    c = authed_client.post(f"{B}/scenarios/{s2['id']}/runs", json={}).json()
    out2 = authed_client.post(f"{B}/runs/compare", json={"run_ids": [a["id"], c["id"]], "keys": ["max"]}).json()
    assert not out2["same_scenario"] and [r["key"] for r in out2["rows"]] == ["max"]
    bad = authed_client.post(f"{B}/runs/compare", json={"run_ids": [a["id"], "00000000-0000-4000-8000-000000000000"]})
    assert bad.status_code == 404
    assert authed_client.post(f"{B}/runs/compare", json={"run_ids": [a["id"], a["id"]]}).status_code == 422


def test_export_csv_json(authed_client):
    s = mk(authed_client, parameters={"steps": 4, "sd": 1.0})
    r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 3}).json()
    res = authed_client.get(f"{B}/runs/{r['id']}/export?format=csv")
    assert res.headers["content-type"].startswith("text/csv") and res.headers["x-aurora-mode"] == "simulation"
    rows = list(csv.reader(io.StringIO(res.text)))
    assert rows[0] == ["t", "x"] and len(rows) == 5
    summ = list(csv.reader(io.StringIO(authed_client.get(f"{B}/runs/{r['id']}/export?format=csv&part=summary").text)))
    assert ["label", "'=evil"] in summ  # formula injection neutralised
    tab = authed_client.get(f"{B}/runs/{r['id']}/export?format=csv&part=table:top").text
    assert "'@cmd" in tab
    assert authed_client.get(f"{B}/runs/{r['id']}/export?format=csv&part=table:zz").status_code == 404
    j = authed_client.get(f"{B}/runs/{r['id']}/export?format=json").json()
    assert j["mode"] == "simulation" and j["run"]["assumptions"] and j["validation_notes"] and j["series"]["x"]
    assert authed_client.get(f"{B}/runs/{r['id']}/export?format=xml").status_code == 422


def test_rbac_and_tenant_isolation(client, as_user, make_ctx, tenant_b):
    owner = make_ctx(["owner"])
    as_user(owner)
    s = mk(client)
    r = client.post(f"{B}/scenarios/{s['id']}/runs", json={}).json()
    viewer = make_ctx(permissions={"sim:read"})
    as_user(viewer)
    assert client.get(f"{B}/scenarios").status_code == 200
    assert client.post(f"{B}/scenarios", json=scenario_body()).status_code == 403
    assert client.post(f"{B}/scenarios/{s['id']}/runs", json={}).status_code == 403
    assert client.delete(f"{B}/scenarios/{s['id']}").status_code == 403
    nothing = make_ctx(permissions=set())
    as_user(nothing)
    assert client.get(f"{B}/status").status_code == 403
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert client.get(f"{B}/scenarios/{s['id']}").status_code == 404
    assert client.get(f"{B}/runs/{r['id']}").status_code == 404
    assert client.get(f"{B}/runs/{r['id']}/export?format=json").status_code == 404
    assert client.get(f"{B}/runs").json()["items"] == []
    assert client.get(f"{B}/scenarios").json()["items"] == []
    assert client.delete(f"{B}/scenarios/{s['id']}").status_code == 404
    assert client.post(f"{B}/runs/compare", json={"run_ids": [r["id"], r["id"]]}).status_code == 422


def test_audit_events_recorded(authed_client, db, owner_ctx):
    from aurora.audit import service as audit

    s = mk(authed_client)
    authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={})
    authed_client.patch(f"{B}/scenarios/{s['id']}", json={"description": "d"})
    authed_client.delete(f"{B}/scenarios/{s['id']}")
    actions = {e.action for e in audit.query_events(db, owner_ctx.tenant_id, limit=100)[0]}
    assert {"sim.scenario.create", "sim.run.create", "sim.run.finish", "sim.scenario.update",
            "sim.scenario.delete"} <= actions


def test_service_registered_and_ephemeral_simulate(client):
    svc = get_service("simulation_engine")
    assert svc is not None and isinstance(svc, SimulationEngine)
    a = svc.simulate("test.walk", {"steps": 6}, seed=5)
    b = svc.simulate("test.walk", {"steps": 6}, seed=5)
    assert a == b and len(a.series["x"]) == 6
    with pytest.raises(Exception, match="non-finite"):
        svc.simulate("test.boom", {}, seed=1)


def test_service_run_scenario(client, session_factory, owner_ctx):
    svc = get_service("simulation_engine")
    with session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        from aurora.sim_core.models import SimScenario

        from .conftest import ASSUME, VALID

        s = SimScenario(tenant_id=owner_ctx.tenant_id, name="x", domain="test.walk", parameters={"steps": 3},
                        assumptions=ASSUME, validation_notes=VALID, created_by=owner_ctx.user_id)
        db.add(s)
        db.flush()
        out = svc.run_scenario(db, owner_ctx, s.id, seed=2, overrides={"sd": 0.5})
        assert out.state == "succeeded" and out.parameters == {"steps": 3, "sd": 0.5} and out.mode == "simulation"


def test_async_task_run(authed_client):
    from aurora.tasks import kinds as task_kinds

    s = mk(authed_client)
    if task_kinds.get_kind("simulation.run") is None:  # task_wiring has not adopted discovered kinds yet
        r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"async_task": True})
        assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
        assert authed_client.get(f"{B}/runs").json()["items"] == []  # no orphan run row
        pytest.skip("simulation.run not registered by tasks wiring in this build")
    r = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 4, "async_task": True}).json()
    assert r.get("task_id"), r
    assert r["state"] == "queued"
    final = r
    for _ in range(100):
        final = authed_client.get(f"{B}/runs/{r['id']}").json()
        if final["state"] in ("succeeded", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert final["state"] == "succeeded", final
    sync = authed_client.post(f"{B}/scenarios/{s['id']}/runs", json={"seed": 4}).json()
    assert final["summary"] == sync["summary"]


def test_task_kind_declared():
    from aurora.sim_core.task_kinds import KINDS

    assert [k.kind for k in KINDS] == ["simulation.run"] and KINDS[0].required_permission == "sim:run"


def test_task_handler_executes_queued_run(client, session_factory, owner_ctx):
    from contextlib import contextmanager

    from aurora.contracts.intelligence import ExecutionContext
    from aurora.contracts.sim_core import SimRunState
    from aurora.sim_core.models import SimRun, SimScenario
    from aurora.sim_core.task_kinds import handle

    from .conftest import ASSUME, VALID

    class Emit:
        task_id = None

        def progress(self, *a): ...

        @contextmanager
        def session(self):
            db = session_factory()
            db.info["tenant_id"] = owner_ctx.tenant_id
            try:
                yield db
                db.commit()
            finally:
                db.close()

    with session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        s = SimScenario(tenant_id=owner_ctx.tenant_id, name="x", domain="test.walk", parameters={"steps": 3},
                        assumptions=ASSUME, validation_notes=VALID, created_by=owner_ctx.user_id)
        db.add(s)
        db.flush()
        r = eng.create_run(db, owner_ctx, s.id, seed=9, overrides={}, state=SimRunState.queued)
        rid = r.id
        db.commit()
    ctx = ExecutionContext(owner_ctx)
    out = handle(ctx, None, {"run_id": str(rid)}, Emit())  # type: ignore[arg-type]
    assert out["state"] == "succeeded" and out["simulated"] is True
    with session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        row = db.get(SimRun, rid)
        assert row.state == "succeeded" and row.summary["final"] == eng.simulate("test.walk", {"steps": 3}, 9).summary["final"]
    # cancelled before start is recorded, not executed
    with session_factory() as db:
        db.info["tenant_id"] = owner_ctx.tenant_id
        r2 = eng.create_run(db, owner_ctx, s.id, seed=1, overrides={}, state=SimRunState.queued)
        rid2 = r2.id
        db.commit()
    ctx2 = ExecutionContext(owner_ctx)
    ctx2.cancel.cancel()
    out2 = handle(ctx2, None, {"run_id": str(rid2)}, Emit())  # type: ignore[arg-type]
    assert out2["state"] == "cancelled"
