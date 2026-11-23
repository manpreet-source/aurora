from __future__ import annotations

import uuid

from aurora import db as aurora_db
from aurora.db import Base
from aurora.rls import generator
from aurora.rls.binding import apply_tenant_setting
from fastapi.testclient import TestClient
from sqlalchemy import create_engine


def test_every_tenant_table_has_policy(app) -> None:  # app fixture loads all module models
    tables = generator.tenant_tables(Base.metadata)
    assert len(tables) > 20
    sql = generator.generate_script(Base.metadata).sql
    covered = set(generator.policy_tables_in_sql(sql))
    assert set(tables) - covered == set()
    for t in tables:
        assert f'ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;' in sql or f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY;' in sql
        assert "FORCE ROW LEVEL SECURITY" in sql


def test_tenant_table_detection_matches_mixin(app) -> None:
    mixin = {m.local_table.name for m in Base.registry.mappers if issubclass(m.class_, aurora_db.TenantMixin)}
    assert mixin <= set(generator.tenant_tables(Base.metadata))


def test_binding_noop_on_sqlite() -> None:
    with create_engine("sqlite://").connect() as c:
        assert apply_tenant_setting(c, uuid.uuid4()) is False


def test_binding_executes_set_config_on_postgres_dialect() -> None:
    class Dia:
        name = "postgresql"

    class Conn:
        dialect = Dia()
        calls: list = []

        def execute(self, stmt, params):
            self.calls.append((str(stmt), params))

    tid = uuid.uuid4()
    c = Conn()
    assert apply_tenant_setting(c, tid) is True
    assert "set_config" in c.calls[0][0] and c.calls[0][1] == {"k": "app.tenant_id", "v": str(tid)}


def test_routes(authed_client: TestClient) -> None:
    r = authed_client.get("/api/v1/rls/status")
    assert r.status_code == 200
    body = r.json()
    assert body["missing_policy"] == [] and body["executed_against_postgres"] is False
    assert body["dialect"] == "sqlite" and body["active"] is False
    s = authed_client.get("/api/v1/rls/script").json()
    assert "UNEXECUTED" in s["sql"] and s["executed_against_postgres"] is False
    assert set(s["tables"]) == set(body["tenant_tables"])


def test_permissions_enforced(client: TestClient, as_user, make_ctx) -> None:
    as_user(make_ctx(permissions=["security:read"]))
    assert client.get("/api/v1/rls/status").status_code == 200
    assert client.get("/api/v1/rls/script").status_code == 403
