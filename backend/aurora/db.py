"""Database: sync SQLAlchemy 2.x, UUID PKs, tz-aware UTC datetimes, automatic tenant isolation.

Tenant isolation (defence in depth, in addition to explicit filters):
  * Session.info["tenant_id"] set  -> every SELECT on a TenantMixin model gets `tenant_id == X` appended
    (with_loader_criteria) and new TenantMixin rows get tenant_id auto-filled / mismatches rejected.
  * Routers obtain such a session through deps.get_tenant_db. Background workers use
    session_scope(factory, tenant_id=...). Cross-tenant system work uses a session WITHOUT tenant_id.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Dialect, ForeignKey, String, TypeDecorator, Uuid, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    sessionmaker,
    with_loader_criteria,
)
from sqlalchemy.pool import StaticPool

from .clock import ensure_utc, utcnow
from .errors import Forbidden
from .ids import new_id

__all__ = ["Base", "IdMixin", "TimestampMixin", "TenantMixin", "UTCDateTime", "JSONType", "make_engine",
           "make_session_factory", "session_scope", "set_tenant_binding", "short_session", "tenant_filter", "ForeignKey", "String"]


class UTCDateTime(TypeDecorator):
    """Stores UTC; always returns tz-aware UTC (SQLite drops tzinfo)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return ensure_utc(value) if value is not None else None

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return ensure_utc(value) if value is not None else None


JSONType = JSON  # alias so modules import one name


class Base(DeclarativeBase):
    type_annotation_map = {uuid.UUID: Uuid(as_uuid=True), datetime: UTCDateTime(), dict[str, Any]: JSON}


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class TenantMixin:
    """Every tenant-owned table includes this. Do NOT add a FK (tenants table belongs to core_auth)."""

    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)


class _TxnLock:
    """Re-entrant (per thread) lock that, unlike threading.RLock, may be released by a different thread than the one that
    acquired it (FastAPI sync dependencies set up and tear down on different pool threads)."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._owner: int | None = None
        self._depth = 0

    def acquire(self, timeout: float) -> bool:
        me, end = threading.get_ident(), time.monotonic() + timeout
        with self._cond:
            while self._depth > 0 and self._owner != me:
                left = end - time.monotonic()
                if left <= 0 or not self._cond.wait(left):
                    return False
            self._owner, self._depth = me, self._depth + 1
            return True

    def release(self) -> None:
        with self._cond:
            self._depth = max(0, self._depth - 1)
            if self._depth == 0:
                self._owner = None
                self._cond.notify_all()


class SerializedStaticPool(StaticPool):
    """StaticPool for the in-memory SQLite test/dev database. There is ONE DBAPI connection shared by every thread, so two
    threads with concurrent transactions corrupt each other ("no such savepoint"). Checkout therefore holds a lock until
    check-in, i.e. one transaction at a time, exactly what a one-connection pool means for a real database. The wait is
    bounded: a thread that still holds a transaction open while waiting on another thread (a test session left open) must
    not deadlock, so after `wait_seconds` the checkout proceeds unserialised (the previous behaviour)."""

    wait_seconds = 5.0

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._txn_lock = _TxnLock()
        self._unserialised = 0

    def _do_get(self) -> Any:
        if not self._txn_lock.acquire(self.wait_seconds):
            self._unserialised += 1
        return super()._do_get()

    def _do_return_conn(self, record: Any) -> None:
        super()._do_return_conn(record)
        if self._unserialised > 0:
            self._unserialised -= 1
        else:
            self._txn_lock.release()


_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def schema_connect_args(schema: str | None) -> dict[str, Any]:
    """psycopg connect args pinning search_path to `schema` (plus `extensions` for extension types)."""
    if not schema:
        return {}
    if not _SCHEMA_RE.match(schema):
        raise ValueError("database schema must match [a-z_][a-z0-9_]{0,62}")
    return {"options": f"-c search_path={schema},extensions"}


def make_engine(url: str, *, echo: bool = False, schema: str | None = None) -> Engine:
    kwargs: dict[str, Any] = {"echo": echo, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in ("sqlite://", "sqlite:///:memory:") or ":memory:" in url:
            kwargs["poolclass"] = SerializedStaticPool  # single shared connection => in-memory DB visible to all threads
    else:
        kwargs["pool_pre_ping"] = True
        if schema:
            kwargs["connect_args"] = schema_connect_args(schema)
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        in_memory = ":memory:" in url or url == "sqlite://"

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn: Any, _rec: Any) -> None:
            if not in_memory:
                # Let SQLAlchemy own transaction boundaries (see _begin below) instead of pysqlite's implicit BEGIN.
                dbapi_conn.isolation_level = None
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if not in_memory:
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.execute("PRAGMA busy_timeout=30000")
            cur.close()

        if not in_memory:
            @event.listens_for(engine, "begin")
            def _begin(conn: Any) -> None:
                # pysqlite is in autocommit mode (isolation_level=None) so we issue BEGIN ourselves. Short unit-of-work
                # sessions (request sessions, session_scope) run BEGIN IMMEDIATE: a deferred transaction that reads
                # and then writes fails INSTANTLY with SQLITE_BUSY ("database is locked", busy_timeout ignored)
                # if another writer committed in between (its snapshot can't be upgraded). Taking the write lock
                # up front makes writers queue on busy_timeout instead. Long-lived sessions (SSE streams) stay
                # DEFERRED so an idle read doesn't pin the single SQLite write lock. Postgres is unaffected (MVCC).
                mode = conn.get_execution_options().get("sqlite_begin", "DEFERRED")
                conn.exec_driver_sql(f"BEGIN {mode}")
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False, future=True)


def short_session(factory: sessionmaker[Session]) -> Session:
    """New session for a short unit of work (request / worker step). On file-backed SQLite it begins transactions
    with BEGIN IMMEDIATE (see make_engine); elsewhere it is a plain factory() session."""
    engine = factory.kw.get("bind")
    if isinstance(engine, Engine) and engine.dialect.name == "sqlite" and not isinstance(engine.pool, StaticPool):
        return factory(bind=engine.execution_options(sqlite_begin="IMMEDIATE"))
    return factory()


@event.listens_for(Session, "do_orm_execute")
def _apply_tenant_filter(state: Any) -> None:
    tid = state.session.info.get("tenant_id")
    if tid is not None and state.is_select:
        state.statement = state.statement.options(
            with_loader_criteria(TenantMixin, lambda cls: cls.tenant_id == tid, include_aliases=True))


@event.listens_for(Session, "before_flush")
def _stamp_tenant(session: Session, _ctx: Any, _instances: Any) -> None:
    tid = session.info.get("tenant_id")
    if tid is None:
        return
    for obj in session.new:
        if isinstance(obj, TenantMixin):
            if getattr(obj, "tenant_id", None) is None:
                obj.tenant_id = tid
            elif obj.tenant_id != tid:
                raise Forbidden("Cross-tenant write blocked", code="tenant_mismatch")


# ---- Postgres row-level-security binding seam (owned by the `rls` module; no-op everywhere else) ----------------------
# `aurora.rls.hooks` registers fn(connection, tenant_id) when settings.rls_enabled and the dialect is PostgreSQL. It runs
# at the start of every transaction of a tenant-scoped session (e.g. SELECT set_config('app.tenant_id', :tid, true)).
_tenant_binding: Callable[[Any, uuid.UUID], None] | None = None


def set_tenant_binding(fn: Callable[[Any, uuid.UUID], None] | None) -> None:
    global _tenant_binding
    _tenant_binding = fn


@event.listens_for(Session, "after_begin")
def _bind_tenant(session: Session, _transaction: Any, connection: Any) -> None:
    tid = session.info.get("tenant_id")
    if tid is not None and _tenant_binding is not None and connection.dialect.name == "postgresql":
        _tenant_binding(connection, tid)


def tenant_filter(stmt: Any, model: Any, tenant_id: uuid.UUID) -> Any:
    """Explicit filter for sessions without info['tenant_id'] (workers, admin tools)."""
    return stmt.where(model.tenant_id == tenant_id)


@contextmanager
def session_scope(factory: sessionmaker[Session], *, tenant_id: uuid.UUID | None = None) -> Iterator[Session]:
    """Own-session unit of work: commit on success, rollback on error. Use in SSE generators / workers."""
    session = short_session(factory)
    if tenant_id is not None:
        session.info["tenant_id"] = tenant_id
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
