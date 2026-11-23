"""Performance fixtures: real app, file-backed SQLite (WAL), real registration/auth per user via Bearer tokens.

Scope and honesty: these measure THIS codebase on THIS machine through FastAPI's in-process TestClient (no network,
no uvicorn, SQLite not Postgres, deterministic local-fallback model, not a real LLM). They are regression guards with
generous thresholds, not capacity claims. Scale workloads with AURORA_PERF_SCALE; dump results with
AURORA_PERF_REPORT=<file.jsonl>.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from aurora.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

API = "/api/v1"
PASSWORD = "correct-horse-battery"


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "performance: measured load/latency tests (slower; real numbers reported)")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "/performance/" in str(item.fspath):
            item.add_marker(pytest.mark.performance)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'perf.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    yield create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    tc = TestClient(app, raise_server_exceptions=False)
    tc.__enter__()
    try:
        yield tc
    finally:
        # A deadlocked server (a finding, reported by the test) must not hang the suite in lifespan shutdown.
        t = threading.Thread(target=tc.__exit__, args=(None, None, None), daemon=True)
        t.start()
        t.join(20)


Headers = dict[str, str]


@pytest.fixture
def register(client: TestClient) -> Callable[..., Headers]:
    """Register a user in a NEW tenant through the real auth route; return Bearer headers (cookies are dropped so
    concurrent users never share a session)."""
    def _reg(label: str = "u") -> Headers:
        tag = uuid.uuid4().hex[:10]
        r = client.post(f"{API}/auth/register", json={
            "email": f"{label}-{tag}@aurora-perf.org", "password": PASSWORD, "display_name": f"Perf {label}",
            "tenant_name": f"Perf Tenant {tag}"})
        if r.status_code == 404:
            pytest.skip("core_auth module not loaded")
        assert r.status_code == 201, r.text
        token = r.cookies.get("aurora_access")
        assert token, "register did not set aurora_access"
        client.cookies.clear()
        return {"Authorization": f"Bearer {token}"}
    return _reg


@pytest.fixture
def owner(register: Callable[..., Headers]) -> Headers:
    return register("owner")


def require_ok(r: Any, code: int = 200) -> Any:
    assert r.status_code == code, f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:300]}"
    return r


@pytest.fixture
def session_factory_for(app: FastAPI, client: TestClient) -> Callable[[], Any]:
    """Un-tenanted session factory (explicit cross-tenant system access, for seeding crash state)."""
    return app.state.session_factory
