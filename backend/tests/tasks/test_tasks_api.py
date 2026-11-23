from __future__ import annotations

import uuid

from aurora.sse import parse_sse

from .conftest import TERMINAL, wait_for

API = "/api/v1/tasks"


def test_module_loaded(app):
    st = {m.name: m.status for m in app.state.module_status}
    assert st["tasks"] == "loaded"


def test_kinds_registered(authed_client):
    kinds = {k["kind"]: k for k in authed_client.get(f"{API}/kinds").json()}
    assert {"system.noop", "llm.complete", "document.ingest", "benchmark.smoke"} <= set(kinds)
    assert kinds["benchmark.smoke"]["maturity"] == "partial"
    assert "properties" in kinds["llm.complete"]["input_schema"]


def test_happy_path_events_steps_and_sse(authed_client, submit):
    t = submit(input={"steps": 3, "step_seconds": 0.01})
    assert t["status"] == "queued" and t["kind"] == "system.noop"
    done = wait_for(authed_client, t["id"], TERMINAL)
    assert done["status"] == "succeeded" and done["progress"] == 1.0
    assert done["result"]["steps_completed"] == 3 and done["attempt"] == 1
    detail = authed_client.get(f"{API}/{t['id']}").json()
    assert [s["status"] for s in detail["steps"]] == ["succeeded"] * 3
    evs = authed_client.get(f"{API}/{t['id']}/events").json()
    seqs = [e["seq"] for e in evs]
    assert seqs == sorted(seqs) == list(range(1, len(seqs) + 1))
    statuses = [e["data"]["status"] for e in evs if e["type"] == "status"]
    assert statuses == ["queued", "running", "succeeded"]
    assert any(e["type"] == "result" for e in evs)
    assert authed_client.get(f"{API}/{t['id']}/events", params={"after_seq": seqs[-2]}).json()[0]["seq"] == seqs[-1]
    # SSE replay after completion ends with `end`; Last-Event-ID resumes
    r = authed_client.get(f"{API}/{t['id']}/events/stream")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    parsed = parse_sse(r.text)
    assert parsed[-1]["event"] == "end"
    assert [int(p["id"]) for p in parsed if p["id"]] == seqs
    r2 = authed_client.get(f"{API}/{t['id']}/events/stream", headers={"Last-Event-ID": str(seqs[-2])})
    assert [int(p["id"]) for p in parse_sse(r2.text) if p["id"]] == [seqs[-1]]


def test_authz_viewer_cannot_create_but_can_read(app, authed_client, as_user, make_ctx, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    viewer = make_ctx(["viewer"])
    as_user(viewer)
    r = authed_client.post(API, json={"kind": "system.noop", "title": "x"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    assert authed_client.get(API).status_code == 200
    assert authed_client.get(f"{API}/{t['id']}").status_code == 404  # not the owner, no tasks:manage
    assert authed_client.post(f"{API}/{t['id']}/cancel").status_code == 403


def test_unauthenticated_is_rejected(client):
    assert client.get(API).status_code == 401


def test_per_user_ownership_and_manage_override(authed_client, as_user, make_ctx, submit, tenant_a):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], TERMINAL)
    other = make_ctx(["analyst"], tenant_id=tenant_a)
    as_user(other)
    assert authed_client.get(f"{API}/{t['id']}").status_code == 404
    assert authed_client.get(API).json()["items"] == []
    assert authed_client.get(f"{API}/{t['id']}/events/stream").status_code == 404
    manager = make_ctx(["operator"], tenant_id=tenant_a)
    as_user(manager)
    assert authed_client.get(f"{API}/{t['id']}").status_code == 200
    assert len(authed_client.get(API).json()["items"]) == 1


def test_tenant_isolation(authed_client, as_user, ctx_b, submit):
    t = submit(input={"steps": 1, "step_seconds": 0})
    wait_for(authed_client, t["id"], TERMINAL)
    as_user(ctx_b)  # owner of ANOTHER tenant: even '*' must not cross tenants
    assert authed_client.get(f"{API}/{t['id']}").status_code == 404
    assert authed_client.post(f"{API}/{t['id']}/cancel").status_code == 404
    assert authed_client.post(f"{API}/{t['id']}/resume").status_code == 404
    assert authed_client.get(f"{API}/{t['id']}/events").status_code == 404
    assert authed_client.get(API).json()["items"] == []
    assert authed_client.get(f"{API}/stats").json()["counts_by_status"]["succeeded"] == 0


def test_validation_errors(authed_client):
    r = authed_client.post(API, json={"kind": "nope", "title": "x"})
    assert r.status_code == 422 and "registered" in r.json()["error"]["details"]
    r = authed_client.post(API, json={"kind": "system.noop", "title": "x", "input": {"steps": 0}})
    assert r.status_code == 422 and r.json()["error"]["details"]["errors"][0]["loc"] == ["steps"]
    r = authed_client.post(API, json={"kind": "system.noop", "title": "x", "input": {"bogus": 1}})
    assert r.status_code == 422
    r = authed_client.post(API, json={"kind": "system.noop", "title": "x", "surprise": 1})
    assert r.status_code == 422
    assert authed_client.get(API, params={"status": "weird"}).status_code == 422
    assert authed_client.get(f"{API}/{uuid.uuid4()}").status_code == 404


def test_idempotency_key(authed_client):
    body = {"kind": "system.noop", "title": "idem", "input": {"steps": 1, "step_seconds": 0}}
    a = authed_client.post(API, json=body, headers={"Idempotency-Key": "k1"})
    b = authed_client.post(API, json=body, headers={"Idempotency-Key": "k1"})
    assert a.json()["id"] == b.json()["id"] and b.headers["Idempotent-Replayed"] == "true"
    c = authed_client.post(API, json={**body, "title": "other"}, headers={"Idempotency-Key": "k1"})
    assert c.status_code == 409 and c.json()["error"]["code"] == "idempotency_key_reuse"


def test_list_filters_and_stats(authed_client, submit):
    a = submit(title="alpha job", input={"steps": 1, "step_seconds": 0})
    b = submit(title="beta job", input={"steps": 1, "step_seconds": 0, "fail_at_step": 1})
    wait_for(authed_client, a["id"], {"succeeded"})
    wait_for(authed_client, b["id"], {"failed"})
    assert [i["id"] for i in authed_client.get(API, params={"q": "alpha"}).json()["items"]] == [a["id"]]
    assert [i["id"] for i in authed_client.get(API, params={"status": "failed"}).json()["items"]] == [b["id"]]
    assert authed_client.get(API, params={"q": "%"}).json()["items"] == []  # LIKE wildcard is escaped
    page = authed_client.get(API, params={"limit": 1}).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    st = authed_client.get(f"{API}/stats").json()
    assert st["counts_by_status"]["succeeded"] == 1 and st["counts_by_status"]["failed"] == 1
    assert st["success_rate_7d"] == 0.5 and st["avg_duration_seconds"] is not None


def test_audit_trail(authed_client, submit, db, tenant_a):
    from aurora.audit.service import query_events

    t = submit(input={"steps": 1, "step_seconds": 0, "fail_at_step": 1})
    wait_for(authed_client, t["id"], {"failed"})
    actions = [e.action for e in query_events(db, tenant_a, limit=50)[0]]
    assert "task.submit" in actions and "task.fail" in actions
