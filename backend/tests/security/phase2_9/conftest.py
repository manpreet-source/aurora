"""Phase 2-9 security suite fixtures. Two tenants, role-scoped contexts (no real model, network, GPU or remote DB).

`actor(ctx)` switches the identity the (real) app sees; every request still goes through the real routers, RBAC,
tenant-bound sessions, policy engine and audit. Nothing here calls an external system.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

import pytest
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from aurora.security import router as sec_router
from aurora.security import service as sec_service
from fastapi.testclient import TestClient

P = "/api/v1"
Make = Callable[..., AuthContext]


def file_db_settings(tmp_path) -> Settings:  # noqa: ANN001
    """File-backed SQLite settings for modules whose routes start worker threads (document ingestion, task engine): the
    default shared in-memory connection cannot serve a worker thread and a request at once (`no such savepoint`).
    Otherwise identical to tests/conftest.py: no .env file, no network, no remote database."""
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'sec.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


@pytest.fixture(autouse=True)
def _reset_security_state() -> None:
    sec_service.clear_stop_cache()
    sec_router.scan_limiter.reset()
    sec_router.evaluate_limiter.reset()


@pytest.fixture
def ctx_a(make_ctx: Make) -> AuthContext:
    return make_ctx(["owner"])


@pytest.fixture
def ctx_b(make_ctx: Make, tenant_b: uuid.UUID) -> AuthContext:
    return make_ctx(["owner"], tenant_id=tenant_b, email="owner-b@example.test")


@pytest.fixture
def actor(client: TestClient, as_user: Callable[[AuthContext | None], None]) -> Callable[[AuthContext], TestClient]:
    def _switch(ctx: AuthContext) -> TestClient:
        as_user(ctx)
        return client
    return _switch


def err_code(r) -> str:  # noqa: ANN001
    try:
        return str(r.json()["error"]["code"])
    except Exception:  # noqa: BLE001
        return f"<no-envelope:{r.status_code}>"
