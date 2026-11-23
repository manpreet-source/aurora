"""API<->DB integration flows: auth, conversations, persistence across restart, RBAC, tenant isolation.

Uses the real core_auth cookie flow (no auth overrides) against a file-backed SQLite DB.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from aurora.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

API = "/api/v1"
PW = "correct-horse-battery"


def _settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'aurora.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@contextmanager
def running(tmp_path: Path) -> Iterator[tuple[FastAPI, Settings]]:
    s = _settings(tmp_path)
    app = create_app(s)
    with TestClient(app):  # run lifespan once so tables exist
        pass
    yield app, s


def _client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _register(c: TestClient, email: str, tenant: str) -> dict[str, Any]:
    r = c.post(f"{API}/auth/register", json={"email": email, "password": PW, "display_name": "U", "tenant_name": tenant})
    if r.status_code == 404:
        pytest.skip("core_auth not loaded")
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return r.json()


def _login(c: TestClient, email: str, password: str = PW) -> Any:
    r = c.post(f"{API}/auth/login", json={"email": email, "password": password})
    if r.status_code == 200:
        c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return r


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[tuple[FastAPI, Settings]]:
    with running(tmp_path) as x:
        yield x


def test_register_login_logout(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as c:
        reg = _register(c, "a@example.com", "Tenant A")
        assert "owner" in reg["user"]["roles"]
        assert c.get(f"{API}/auth/me").status_code == 200
        assert c.post(f"{API}/auth/logout").status_code == 204
        assert c.get(f"{API}/auth/me").status_code == 401
    with _client(app) as c2:
        assert _login(c2, "a@example.com", "wrong-password-xx").status_code == 401
        assert c2.get(f"{API}/auth/me").status_code == 401
        assert _login(c2, "a@example.com").status_code == 200
        assert c2.get(f"{API}/auth/me").json()["user"]["email"] == "a@example.com"


def test_unauthenticated_denied(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as c:
        assert c.get(f"{API}/conversations").status_code == 401
        assert c.post(f"{API}/conversations", json={"title": "x"}).status_code == 401


def test_create_conversation_and_validation(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as c:
        _register(c, "a@example.com", "Tenant A")
        r = c.post(f"{API}/conversations", json={"title": "Hello"})
        assert r.status_code == 201, r.text
        cid = r.json()["id"]
        assert c.get(f"{API}/conversations/{cid}").json()["title"] == "Hello"
        assert any(x["id"] == cid for x in c.get(f"{API}/conversations").json()["items"])
        assert c.post(f"{API}/conversations", json={"title": "x" * 500}).status_code in (400, 422)


def test_persistence_across_app_restart(tmp_path: Path) -> None:
    with running(tmp_path) as (app1, _):
        with _client(app1) as c:
            _register(c, "a@example.com", "Tenant A")
            cid = c.post(f"{API}/conversations", json={"title": "Persist me"}).json()["id"]
        app1.state.engine.dispose() if hasattr(app1.state, "engine") else None
    # brand-new app object on the same SQLite file
    app2 = create_app(_settings(tmp_path))
    with _client(app2) as c2:
        assert _login(c2, "a@example.com").status_code == 200
        got = c2.get(f"{API}/conversations/{cid}")
        assert got.status_code == 200, got.text
        assert got.json()["title"] == "Persist me"


def test_rbac_denial_for_viewer(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as owner:
        _register(owner, "o@example.com", "Tenant A")
        r = owner.post(f"{API}/users", json={"email": "v@example.com", "password": PW, "display_name": "V",
                                              "roles": ["viewer"]}, headers={"Idempotency-Key": "k-viewer-1"})
        assert r.status_code == 201, r.text
    with _client(app) as v:
        assert _login(v, "v@example.com").status_code == 200
        assert v.post(f"{API}/conversations", json={"title": "no"}).status_code == 403
        assert v.post(f"{API}/users", json={"email": "z@example.com", "password": PW, "display_name": "Z"},
                      headers={"Idempotency-Key": "k-z"}).status_code == 403
        assert v.get(f"{API}/rbac/roles").status_code == 403


def test_tenant_and_user_isolation(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as a, _client(app) as b:
        _register(a, "a@example.com", "Tenant A")
        _register(b, "b@example.com", "Tenant B")
        cid = a.post(f"{API}/conversations", json={"title": "secret-A"}).json()["id"]
        assert b.get(f"{API}/conversations/{cid}").status_code == 404
        assert b.get(f"{API}/conversations/{cid}/messages").status_code == 404
        assert b.patch(f"{API}/conversations/{cid}", json={"title": "pwn"}).status_code == 404
        assert b.delete(f"{API}/conversations/{cid}").status_code == 404
        assert all(x["id"] != cid for x in b.get(f"{API}/conversations").json()["items"])
        assert a.get(f"{API}/conversations/{cid}").json()["title"] == "secret-A"


def test_same_tenant_other_user_cannot_read_conversation(stack: tuple[FastAPI, Settings]) -> None:
    app, _ = stack
    with _client(app) as owner:
        _register(owner, "o@example.com", "Tenant A")
        owner.post(f"{API}/users", json={"email": "an@example.com", "password": PW, "display_name": "An",
                                          "roles": ["analyst"]}, headers={"Idempotency-Key": "k-an"})
        cid = owner.post(f"{API}/conversations", json={"title": "mine"}).json()["id"]
    with _client(app) as an:
        assert _login(an, "an@example.com").status_code == 200
        assert an.get(f"{API}/conversations/{cid}").status_code == 404
