from __future__ import annotations

BASE = "/api/v1/compute"


def test_module_loaded(app):
    st = {m.name if hasattr(m, "name") else m["name"]: m for m in app.state.module_status}["compute"]
    status = st.status if hasattr(st, "status") else st["status"]
    assert status == "loaded", st


def test_hardware_status_limits(authed_client):
    c = authed_client
    r = c.get(f"{BASE}/hardware")
    assert r.status_code == 200 and r.json()["cpu_logical"] >= 1 and r.json()["accelerator"] in {"cuda", "metal", "none"}
    r = c.get(f"{BASE}/status")
    assert r.status_code == 200 and 0 <= r.json()["ram_percent"] <= 100 and r.json()["cloud_enabled"] is False
    assert c.get(f"{BASE}/limits").json()["max_concurrent_tasks"] == 2


def test_update_limits_and_validation(authed_client):
    c = authed_client
    r = c.put(f"{BASE}/limits", json={"max_concurrent_tasks": 4, "cloud_enabled": True})
    assert r.status_code == 200 and r.json()["max_concurrent_tasks"] == 4 and r.json()["cloud_enabled"] is True
    assert c.get(f"{BASE}/limits").json()["max_concurrent_tasks"] == 4
    assert c.get(f"{BASE}/status").json()["cloud_enabled"] is True
    assert c.put(f"{BASE}/limits", json={"max_cpu_percent": 5}).status_code == 422
    assert c.put(f"{BASE}/limits", json={"bogus": 1}).status_code == 422


def test_decide(authed_client):
    c = authed_client
    r = c.post(f"{BASE}/decide", json={"kind": "llm.complete", "est_tokens": 100})
    assert r.status_code == 200 and r.json()["target"] in {"local", "queue"} and r.json()["cloud_available"] is False
    r = c.post(f"{BASE}/decide", json={"kind": "x", "est_memory_mb": 10**9, "data_sensitivity": "confidential"})
    assert r.json()["target"] == "deny" and "confidential" in r.json()["reason"]
    c.put(f"{BASE}/limits", json={"cloud_enabled": True})
    r = c.post(f"{BASE}/decide", json={"kind": "x", "est_memory_mb": 10**9})
    assert r.json()["target"] == "deny" and "unavailable" in r.json()["reason"]  # no executor exists
    assert c.post(f"{BASE}/decide", json={"kind": "x", "data_sensitivity": "secret"}).status_code == 422


def test_rbac(client, as_user, make_ctx):
    as_user(make_ctx(permissions={"compute:read"}))
    assert client.get(f"{BASE}/hardware").status_code == 200
    assert client.post(f"{BASE}/decide", json={"kind": "x"}).status_code == 200
    r = client.put(f"{BASE}/limits", json={"cloud_enabled": True})
    assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(permissions=set()))
    for path in ("hardware", "status", "limits"):
        assert client.get(f"{BASE}/{path}").status_code == 403


def test_unauthenticated(client):
    assert client.get(f"{BASE}/hardware").status_code == 401
    assert client.put(f"{BASE}/limits", json={}).status_code == 401


def test_tenant_isolation(client, as_user, make_ctx, tenant_b):
    as_user(make_ctx(["owner"]))
    client.put(f"{BASE}/limits", json={"max_concurrent_tasks": 7})
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert client.get(f"{BASE}/limits").json()["max_concurrent_tasks"] == 2
    client.put(f"{BASE}/limits", json={"max_concurrent_tasks": 3})
    as_user(make_ctx(["owner"]))
    assert client.get(f"{BASE}/limits").json()["max_concurrent_tasks"] == 7


def test_overview_contributor_registered(client):
    from aurora.registry import overview_contributors
    assert "compute" in overview_contributors()
