"""Phase 9 core_auth extensions with REAL users and bearer tokens: sessions, admin session views, lockouts, MFA.

The owner of tenant B (all permissions) must not be able to see, revoke or clear anything that belongs to tenant A."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from .conftest import P

PW = "correct-horse-battery"


def _bearer(c: TestClient) -> dict[str, str]:
    tok = c.cookies.get("aurora_access")
    c.cookies.clear()
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
def two_tenants(client: TestClient) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for tag in ("a", "b"):
        r = client.post(f"{P}/auth/register", json={"email": f"owner-{tag}@example.com", "password": PW,
                                                    "display_name": f"Owner {tag}", "tenant_name": f"Tenant {tag}"})
        assert r.status_code == 201, r.text
        out[tag] = {"h": _bearer(client), "uid": r.json()["user"]["id"], "tid": r.json()["tenant"]["id"]}
    return out


def test_admin_session_views_do_not_cross_tenants(client: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    mine = client.get(f"{P}/users/{a['uid']}/sessions", headers=a["h"])
    assert mine.status_code == 200 and mine.json(), "control: tenant A's owner sees own sessions"
    r = client.get(f"{P}/users/{a['uid']}/sessions", headers=b["h"])
    assert r.status_code == 404 or (r.status_code == 200 and r.json() == []), r.text
    r = client.post(f"{P}/users/{a['uid']}/sessions/revoke-all", headers=b["h"])
    assert r.status_code in (204, 404), r.text
    assert client.get(f"{P}/auth/me", headers=a["h"]).status_code == 200, "tenant B revoked tenant A's session"
    assert client.get(f"{P}/users/{a['uid']}/sessions", headers=a["h"]).json(), "A's sessions were revoked by B"


def test_own_session_revocation_cannot_target_a_foreign_session(client: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    sid = client.get(f"{P}/auth/sessions", headers=a["h"]).json()[0]["id"]
    r = client.delete(f"{P}/auth/sessions/{sid}", headers=b["h"])
    assert r.status_code in (204, 404)
    assert client.get(f"{P}/auth/me", headers=a["h"]).status_code == 200
    assert all(s["id"] != sid for s in client.get(f"{P}/auth/sessions", headers=b["h"]).json())


def test_lockouts_are_tenant_scoped(client: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    for _ in range(6):  # lock tenant A's owner account via failed logins
        client.post(f"{P}/auth/login", json={"email": "owner-a@example.com", "password": "wrong-password-123"})
    la = client.get(f"{P}/auth/lockouts", headers=a["h"]).json()
    assert la, "control: A's lockout is visible to A's admin"
    assert "owner-a" not in str(client.get(f"{P}/auth/lockouts", headers=b["h"]).json())
    r = client.post(f"{P}/auth/lockouts/{la[0]['id']}/clear", headers=b["h"])
    assert r.status_code in (204, 404)
    assert client.get(f"{P}/auth/lockouts", headers=a["h"]).json(), "tenant B cleared tenant A's lockout"


def test_a_user_cannot_use_admin_session_routes_without_users_manage(client: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    viewer = client.post(f"{P}/users", headers=a["h"], json={"email": "v@example.com", "password": PW,
                                                             "display_name": "v", "roles": ["viewer"]})
    assert viewer.status_code == 201
    client.post(f"{P}/auth/login", json={"email": "v@example.com", "password": PW})
    vh = _bearer(client)
    assert client.get(f"{P}/users/{a['uid']}/sessions", headers=vh).status_code == 403
    assert client.post(f"{P}/users/{a['uid']}/sessions/revoke-all", headers=vh).status_code == 403
    assert client.get(f"{P}/auth/lockouts", headers=vh).status_code == 403
