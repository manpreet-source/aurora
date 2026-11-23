"""Fixtures for tasks tests: real app + real DbWorkflowEngine (started by lifespan), polling helpers."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient

TERMINAL = {"succeeded", "failed", "cancelled"}


def wait_for(client: TestClient, task_id: str, statuses: set[str], timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        r = client.get(f"/api/v1/tasks/{task_id}")
        assert r.status_code == 200, r.text
        last = r.json()
        if last["status"] in statuses:
            return last
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} never reached {statuses}; last={last.get('status')} err={last.get('error')}")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """File-backed SQLite (WAL): the runner's worker threads need real connections. An in-memory StaticPool DB
    shares ONE connection across threads, so concurrent request/worker transactions would interleave."""
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'tasks.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@pytest.fixture
def submit(authed_client: TestClient) -> Callable[..., dict[str, Any]]:
    def _submit(kind: str = "system.noop", title: str = "t", input: dict[str, Any] | None = None,
                **extra: Any) -> dict[str, Any]:
        r = authed_client.post("/api/v1/tasks", json={"kind": kind, "title": title, "input": input or {}, **extra})
        assert r.status_code == 202, r.text
        return r.json()
    return _submit


@pytest.fixture
def engine(app: Any, client: TestClient) -> Any:
    eng = app.state.workflow_engine
    assert eng.started
    return eng


@pytest.fixture
def ctx_b(make_ctx: Callable[..., AuthContext], tenant_b: uuid.UUID) -> AuthContext:
    return make_ctx(["owner"], tenant_id=tenant_b)


@pytest.fixture
def allow_kinds(authed_client: TestClient) -> Callable[..., None]:
    """Seeded policies only cover system.noop/llm.complete; other kinds need approval unless a policy allows."""
    def _allow(*kinds: str) -> None:
        for k in kinds:
            r = authed_client.post("/api/v1/security/policies", json={
                "name": f"test-allow-{k}", "action_pattern": f"task.run.{k}", "risk_level": "low",
                "decision": "allow"})
            assert r.status_code == 201, r.text
    return _allow
