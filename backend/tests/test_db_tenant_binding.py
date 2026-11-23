"""The RLS binding seam in db.py: calls the registered hook only for tenant-scoped PostgreSQL transactions."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

from aurora import db as dbmod


def test_binding_seam_is_noop_on_sqlite_and_calls_hook_on_postgres():
    calls: list[tuple[object, uuid.UUID]] = []
    dbmod.set_tenant_binding(lambda conn, tid: calls.append((conn, tid)))
    try:
        tid = uuid.uuid4()
        sess = SimpleNamespace(info={"tenant_id": tid})
        dbmod._bind_tenant(sess, None, SimpleNamespace(dialect=SimpleNamespace(name="sqlite")))
        dbmod._bind_tenant(SimpleNamespace(info={}), None, SimpleNamespace(dialect=SimpleNamespace(name="postgresql")))
        assert calls == []
        pg = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
        dbmod._bind_tenant(sess, None, pg)
        assert calls == [(pg, tid)]
    finally:
        dbmod.set_tenant_binding(None)
