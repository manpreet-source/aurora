"""TaskEmitter: the handler's only write channel to task state (progress, steps, logs, checkpoints)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from threading import RLock
from typing import Any

from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.intelligence import ExecutionContext
from ..db import session_scope

# An in-memory SQLite engine uses ONE shared connection (StaticPool); worker threads must not interleave
# transactions on it. Real engines (file SQLite/WAL, Postgres) get a no-op lock.
_SHARED_LOCK = RLock()


def db_lock(factory: sessionmaker[Session]) -> AbstractContextManager[Any]:
    bind = factory.kw.get("bind")
    return _SHARED_LOCK if bind is not None and isinstance(bind.pool, StaticPool) else nullcontext()


@contextmanager
def tenant_session(factory: sessionmaker[Session], tenant_id: uuid.UUID | None) -> Iterator[Session]:
    """Own-session unit of work for workers (tenant-scoped; tenant_id=None => explicit cross-tenant system work)."""
    with db_lock(factory), session_scope(factory, tenant_id=tenant_id) as db:
        yield db


class TaskEmitter:
    """Each call persists in its own short transaction, so progress survives a crash and SSE clients see it."""

    def __init__(self, factory: sessionmaker[Session], auth: AuthContext, task_id: uuid.UUID,
                 exec_ctx: ExecutionContext | None = None) -> None:
        self._factory, self._auth, self.task_id = factory, auth, task_id
        self._exec = exec_ctx
        self.last_progress = 0.0

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Tenant-scoped session for service calls made by the handler (commits on exit)."""
        with tenant_session(self._factory, self._auth.tenant_id) as db:
            yield db

    def _event(self, type_: str, data: dict[str, Any], **task_fields: Any) -> None:
        from . import service  # local: service imports runtime

        with self.session() as db:
            service.append_event_by_id(db, self._auth.tenant_id, self.task_id, type_, data, **task_fields)

    def progress(self, value: float, message: str | None = None) -> None:
        value = max(0.0, min(1.0, float(value)))
        self.last_progress = value
        data: dict[str, Any] = {"progress": value}
        if message:
            data["message"] = message
        self._event("progress", data, progress=value)

    def log(self, level: str, message: str) -> None:
        self._event("log", {"level": level, "message": message[:2000]})

    def step(self, index: int, name: str, status: str = "running", detail: str | None = None) -> None:
        """Record a step. Starting a step (status='running') is a STOP checkpoint: raises SystemStopped."""
        from . import gates, service

        if status == "running":
            if self._exec is not None:
                self._exec.check()
            with self.session() as db:
                gates.assert_not_stopped(db, self._auth)
        with self.session() as db:
            service.upsert_step(db, self._auth.tenant_id, self.task_id, index, name, status, detail)
            service.append_event_by_id(db, self._auth.tenant_id, self.task_id, "step",
                                       {"index": index, "name": name, "status": status,
                                        **({"detail": detail} if detail else {})})

    def checkpoint(self, data: dict[str, Any]) -> None:
        """Persist resume state (JSON-serialisable). A resumed attempt receives it as TaskContext.checkpoint."""
        from . import service

        with self.session() as db:
            service.save_checkpoint(db, self._auth.tenant_id, self.task_id, data)

    def meta(self, *, model: dict[str, Any] | None = None, score: float | None = None) -> None:
        from . import service

        with self.session() as db:
            service.save_meta(db, self._auth.tenant_id, self.task_id, model=model, score=score)

    def now(self) -> Any:
        return utcnow()
