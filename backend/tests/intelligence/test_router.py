from __future__ import annotations

from aurora.intelligence.hooks import get_registry

from .test_registry import Double

API = "/api/v1/intelligence/modules"


def test_module_loaded(app):
    assert {m.name: m.status for m in app.state.module_status}["intelligence"] == "loaded"


def test_auth_and_permission_required(client, as_user, make_ctx):
    assert client.get(API).status_code == 401
    as_user(make_ctx(permissions=set()))
    r = client.get(API)
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"


def test_empty_by_default(authed_client):
    r = authed_client.get(API)
    assert r.status_code == 200 and r.json() == []


def test_lists_registered_modules_read_only(app, authed_client):
    reg = get_registry(app)
    reg.register(Double("b"), priority=2)
    reg.register(Double("a", init_error=True), priority=1)
    reg.initialize_all()
    rows = authed_client.get(API).json()
    assert [r["name"] for r in rows] == ["a", "b"]
    assert rows[0]["state"] == "failed" and rows[0]["health"] == "down" and "boom" in rows[0]["error"]
    assert rows[1]["state"] == "ready" and rows[1]["maturity"] == "simulated"
    assert authed_client.post(API, json={}).status_code in (403, 405)


def test_lifespan_initializes_and_shuts_down(app, as_user, owner_ctx):
    from fastapi.testclient import TestClient

    m = Double("life")
    get_registry(app).register(m)
    with TestClient(app) as c:
        assert get_registry(app).get("life").state == "ready"
        as_user(owner_ctx)
        assert c.get(API).json()[0]["name"] == "life"
    assert m.shut
