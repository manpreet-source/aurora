"""Authz suite fixtures: a real two-tenant world (real register/login, bearer tokens, no auth overrides)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

P = "/api/v1"
PW = "correct-horse-battery"
ROLES = ("viewer", "analyst", "operator", "admin")


def _bearer(c: TestClient) -> dict[str, str]:
    tok = c.cookies.get("aurora_access")
    c.cookies.clear()  # bearer-only from here on: no cookie jar leaking identity between calls
    return {"Authorization": f"Bearer {tok}"}


@dataclass
class World:
    client: TestClient
    tenant_a: str = ""
    tenant_b: str = ""
    h: dict[str, dict[str, str]] = field(default_factory=dict)   # tenant A: role -> auth headers (incl. "owner")
    ids: dict[str, str] = field(default_factory=dict)            # tenant A: role -> user id
    b_owner: dict[str, str] = field(default_factory=dict)        # tenant B owner headers
    b_owner_id: str = ""

    def login(self, email: str) -> dict[str, str]:
        r = self.client.post(f"{P}/auth/login", json={"email": email, "password": PW})
        assert r.status_code == 200, r.text
        return _bearer(self.client)


@pytest.fixture
def world(client: TestClient) -> World:
    w = World(client)
    r = client.post(f"{P}/auth/register", json={"email": "owner-a@example.com", "password": PW,
                                                "display_name": "Owner A", "tenant_name": "Tenant A"})
    assert r.status_code == 201, r.text
    w.tenant_a = r.json()["tenant"]["id"]
    w.ids["owner"] = r.json()["user"]["id"]
    w.h["owner"] = _bearer(client)
    for role in ROLES:
        u = client.post(f"{P}/users", headers=w.h["owner"], json={
            "email": f"{role}-a@example.com", "password": PW, "display_name": role, "roles": [role]})
        assert u.status_code == 201, u.text
        w.ids[role] = u.json()["id"]
        w.h[role] = w.login(f"{role}-a@example.com")
    rb = client.post(f"{P}/auth/register", json={"email": "owner-b@example.com", "password": PW,
                                                 "display_name": "Owner B", "tenant_name": "Tenant B"})
    assert rb.status_code == 201, rb.text
    w.tenant_b = rb.json()["tenant"]["id"]
    w.b_owner_id = rb.json()["user"]["id"]
    w.b_owner = _bearer(client)
    return w


def fill(path: str) -> str:
    """Replace every {param} with a fresh uuid."""
    import re
    return re.sub(r"\{[^}/]+\}", lambda _m: str(uuid.uuid4()), path)
