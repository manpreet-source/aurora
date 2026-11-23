from __future__ import annotations

import uuid

BASE = "/api/v1/budgets"


def test_crud_and_check(authed_client):
    c = authed_client
    r = c.post(BASE, json={"max_tokens": 100, "period": "day"})
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    assert r.json()["used_tokens"] == 0 and r.json()["hard_limit"] is True
    assert [b["id"] for b in c.get(BASE).json()] == [bid]
    r = c.post(f"{BASE}/check", json={"tokens": 150})
    assert r.status_code == 200 and r.json()["allowed"] is False and r.json()["violated_budget_ids"] == [bid]
    assert c.post(f"{BASE}/check", json={"tokens": 10}).json()["allowed"] is True
    r = c.patch(f"{BASE}/{bid}", json={"hard_limit": False})
    assert r.status_code == 200 and r.json()["hard_limit"] is False
    assert c.delete(f"{BASE}/{bid}").status_code == 204
    assert c.delete(f"{BASE}/{bid}").status_code == 404
    assert c.get(BASE).json() == []


def test_unknown_fields_and_validation(authed_client):
    assert authed_client.post(BASE, json={"max_tokens": 1, "bogus": 1}).status_code == 422
    assert authed_client.post(BASE, json={"max_tokens": 0}).status_code == 422
    r = authed_client.post(BASE, json={})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert authed_client.patch(f"{BASE}/{uuid.uuid4()}", json={"enabled": False}).status_code == 404


def test_rbac(client, as_user, make_ctx):
    viewer = make_ctx(permissions={"budgets:read"})
    as_user(viewer)
    assert client.get(BASE).status_code == 200
    assert client.post(f"{BASE}/check", json={}).status_code == 200
    for r in (client.post(BASE, json={"max_tokens": 1}), client.patch(f"{BASE}/{uuid.uuid4()}", json={}),
              client.delete(f"{BASE}/{uuid.uuid4()}")):
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    as_user(make_ctx(permissions=set()))
    assert client.get(BASE).status_code == 403


def test_unauthenticated(client):
    assert client.get(BASE).status_code == 401


def test_api_tenant_isolation(client, as_user, make_ctx, tenant_b):
    as_user(make_ctx(["owner"]))
    bid = client.post(BASE, json={"max_tokens": 1}).json()["id"]
    as_user(make_ctx(["owner"], tenant_id=tenant_b))
    assert client.get(BASE).json() == []
    assert client.patch(f"{BASE}/{bid}", json={"enabled": False}).status_code == 404
    assert client.delete(f"{BASE}/{bid}").status_code == 404
    assert client.post(f"{BASE}/check", json={"tokens": 99}).json()["allowed"] is True


def test_overview_contributor_registered(client):
    from aurora.registry import overview_contributors
    assert "budgets" in overview_contributors()
