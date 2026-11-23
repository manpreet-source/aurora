"""Shared fixtures. In-memory SQLite (StaticPool), TestClient, auth helpers.

Auth fixtures (work before core_auth exists):
  * `authed_client`     : client whose get_auth_context is overridden with an owner AuthContext (tenant A)
  * `as_user(ctx)`      : switch the override on `client`/`app` to any AuthContext (e.g. other tenant, viewer)
  * `make_ctx(...)`     : build an AuthContext for a role set / explicit permissions
  * `registered_client` : REAL cookie login through /auth/register (skips if core_auth is not loaded)
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from aurora.config import Settings
from aurora.contracts.common import AuthContext
from aurora.contracts.rbac import permissions_for_roles
from aurora.deps import get_auth_context
from aurora.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture(scope="session")
def _pg_schema() -> Iterator[str | None]:
    """AURORA_TEST_PG_URL opt-in: ONE throwaway schema built by `alembic upgrade head` (so migrations are exercised
    too), dropped at the end of the session. Tests get a clean state through TRUNCATE (see `settings`)."""
    pg_url = os.environ.get("AURORA_TEST_PG_URL")
    if not pg_url:
        yield None
        return
    import subprocess
    import sys

    from sqlalchemy import create_engine, text

    schema = f"t_{uuid.uuid4().hex[:12]}"
    env = {**os.environ, "AURORA_DATABASE_URL": pg_url, "AURORA_DATABASE_SCHEMA": schema}
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=root, env=env, check=True)  # noqa: S603
    try:
        yield schema
    finally:
        admin = create_engine(pg_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def settings(tmp_path: Path, _pg_schema: str | None) -> Settings:
    """SQLite in memory by default; PostgreSQL (migrated schema, truncated per test) with AURORA_TEST_PG_URL."""
    base = dict(env="test", data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                log_level="WARNING", strict_modules=False)
    if _pg_schema is None:
        return Settings(_env_file=None, database_url="sqlite://", **base)
    from sqlalchemy import create_engine, text

    pg_url = os.environ["AURORA_TEST_PG_URL"]
    eng = create_engine(pg_url, connect_args={"options": f"-c search_path={_pg_schema}"})
    with eng.begin() as c:
        names = [r[0] for r in c.execute(text("select tablename from pg_tables where schemaname=:s and tablename<>'alembic_version'"), {"s": _pg_schema})]
        if names:
            c.execute(text("TRUNCATE " + ", ".join(f'"{_pg_schema}"."{n}"' for n in names) + " RESTART IDENTITY CASCADE"))
    eng.dispose()
    return Settings(_env_file=None, database_url=pg_url, database_schema=_pg_schema, auto_create_tables=False, **base)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    application = create_app(settings)
    yield application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as c:  # context manager => lifespan (create_all, hooks)
        yield c


@pytest.fixture
def session_factory(app: FastAPI, client: TestClient) -> sessionmaker[Session]:
    return app.state.session_factory


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Un-tenanted session (set db.info['tenant_id'] = ... to test isolation)."""
    s = session_factory()
    try:
        yield s
    finally:
        s.rollback()
        s.close()


@pytest.fixture
def tenant_a() -> uuid.UUID:
    return uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


@pytest.fixture
def tenant_b() -> uuid.UUID:
    return uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")


@pytest.fixture
def make_ctx(tenant_a: uuid.UUID) -> Callable[..., AuthContext]:
    def _make(roles: list[str] | None = None, *, tenant_id: uuid.UUID | None = None,
              permissions: set[str] | None = None, user_id: uuid.UUID | None = None,
              email: str = "user@example.test") -> AuthContext:
        roles = roles or ["owner"]
        perms = frozenset(permissions) if permissions is not None else permissions_for_roles(roles)
        return AuthContext(user_id=user_id or uuid.uuid4(), tenant_id=tenant_id or tenant_a, email=email,
                           roles=roles, permissions=perms)
    return _make


@pytest.fixture
def owner_ctx(make_ctx: Callable[..., AuthContext]) -> AuthContext:
    return make_ctx(["owner"])


@pytest.fixture
def as_user(app: FastAPI) -> Callable[[AuthContext | None], None]:
    def _set(ctx: AuthContext | None) -> None:
        if ctx is None:
            app.dependency_overrides.pop(get_auth_context, None)
        else:
            app.dependency_overrides[get_auth_context] = lambda: ctx
    return _set


@pytest.fixture
def authed_client(client: TestClient, as_user: Callable[[AuthContext | None], None],
                  owner_ctx: AuthContext) -> TestClient:
    as_user(owner_ctx)
    return client


@pytest.fixture
def registered_client(client: TestClient) -> TestClient:
    """Real login via cookies. Skips when core_auth is not implemented yet."""
    body = {"email": "owner@example.test", "password": "correct-horse-battery", "display_name": "Owner",
            "tenant_name": "Test Tenant"}
    r = client.post("/api/v1/auth/register", json=body)
    if r.status_code == 404:
        pytest.skip("core_auth module not loaded")
    assert r.status_code == 201, r.text
    csrf = r.json()["csrf_token"]
    client.headers["X-CSRF-Token"] = csrf
    return client


# ---- shared stub model (Phase 2-9): deterministic, scripted, clearly labelled simulated -----------------------------
class StubLLM:
    """Scripted stand-in for `aurora.gateway_routing.invoke.complete`. NOT a model: every result is flagged `simulated`.

    Usage in a test:  `stub_llm.script(["plan text", "worker answer"])` (replies consumed in order, then the last one
    repeats) or `stub_llm.handler = lambda messages: "..."`; inspect `stub_llm.calls` (list of message lists).
    Production code MUST call it as `from aurora.gateway_routing import invoke; invoke.complete(...)` (a
    `from ... import complete` binds before the patch and bypasses the stub)."""

    LABEL = "test stub (scripted, not an LLM)"

    def __init__(self) -> None:
        self.calls: list[list] = []
        self._replies: list[str] = ["stub reply"]
        self.handler: Callable[[list], str] | None = None
        self.fail_with: Exception | None = None

    def script(self, replies: list[str]) -> None:
        self._replies = list(replies) or ["stub reply"]

    def __call__(self, db, ctx, messages, **kw):  # noqa: ANN001, ANN003, ANN204
        from aurora.contracts.gateway import CompletionResult, ProviderKind, RouteDecision, Usage

        self.calls.append(list(messages))
        if self.fail_with is not None:
            raise self.fail_with
        text = self.handler(messages) if self.handler else (self._replies.pop(0) if len(self._replies) > 1 else self._replies[0])
        n = max(1, len(text) // 4)
        res = CompletionResult(text=text, model="stub-model", provider_kind=ProviderKind.local_fallback, simulated=True,
                               label=self.LABEL, usage=Usage(prompt_tokens=n, completion_tokens=n, total_tokens=2 * n))
        dec = RouteDecision(model_id=uuid.uuid4(), provider_id=uuid.uuid4(), provider_kind=ProviderKind.local_fallback,
                            model_name="stub-model", simulated=True, reason="test stub", fallbacks=[])
        return res, dec


@pytest.fixture
def stub_llm(monkeypatch: pytest.MonkeyPatch) -> StubLLM:
    import aurora.gateway_routing.invoke as invoke

    stub = StubLLM()
    monkeypatch.setattr(invoke, "complete", stub)
    return stub
