"""Task routes (see docs/CONTRACT.md section 6). Thin: authorise, call service, shape response."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.tasks import (
    TERMINAL_STATUSES,
    TaskCreate,
    TaskDetail,
    TaskEventOut,
    TaskKindOut,
    TaskOut,
    TaskStats,
)
from ..db import session_scope
from ..deps import get_tenant_db, require_permissions
from ..errors import BadRequest, Unavailable
from ..idempotency import IdempotencyGuard
from ..sse import sse_comment, sse_event, sse_response
from . import service
from .runtime import db_lock

log = logging.getLogger("aurora.tasks.router")
router = APIRouter(tags=["tasks"])

TERMINAL = frozenset(x.value for x in TERMINAL_STATUSES)
STREAM_POLL_SECONDS = 0.4
HEARTBEAT_SECONDS = 15.0


def _engine(request: Request) -> Any:
    engine = getattr(request.app.state, "workflow_engine", None)
    err = getattr(request.app.state, "workflow_engine_error", None)
    if engine is None and err:
        raise Unavailable(f"Workflow engine unavailable: {err}")
    return engine


@router.get("/tasks/kinds", response_model=list[TaskKindOut])
def list_kinds(ctx: AuthContext = Depends(require_permissions("tasks:read"))) -> list[TaskKindOut]:
    return service.kind_list()


@router.get("/tasks/stats", response_model=TaskStats)
def stats(ctx: AuthContext = Depends(require_permissions("tasks:read")),
          db: Session = Depends(get_tenant_db)) -> TaskStats:
    return service.stats(db, ctx)


@router.post("/tasks", status_code=202, response_model=TaskOut)
def create_task(body: TaskCreate, request: Request, ctx: AuthContext = Depends(require_permissions("tasks:create")),
                db: Session = Depends(get_tenant_db)) -> Response:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out = service.submit(db, ctx, body, _engine(request))
    return guard.store(202, out.model_dump(mode="json"))


@router.get("/tasks", response_model=Page[TaskOut])
def list_tasks(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
               kind: str | None = None, q: str | None = Query(None, max_length=200),
               ctx: AuthContext = Depends(require_permissions("tasks:read")),
               db: Session = Depends(get_tenant_db)) -> Page[TaskOut]:
    items, nxt = service.list_tasks(db, ctx, limit=limit, cursor=cursor, status=status, kind=kind, q=q)
    return Page[TaskOut](items=items, next_cursor=nxt)


@router.get("/tasks/{task_id}", response_model=TaskDetail)
def get_task(task_id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("tasks:read")),
             db: Session = Depends(get_tenant_db)) -> TaskDetail:
    return service.detail(db, ctx, task_id)


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: uuid.UUID, request: Request,
                ctx: AuthContext = Depends(require_permissions("tasks:create")),
                db: Session = Depends(get_tenant_db)) -> TaskOut:
    return service.cancel(db, ctx, task_id, _engine(request))


@router.post("/tasks/{task_id}/resume", response_model=TaskOut)
def resume_task(task_id: uuid.UUID, request: Request,
                ctx: AuthContext = Depends(require_permissions("tasks:create")),
                db: Session = Depends(get_tenant_db)) -> TaskOut:
    return service.resume(db, ctx, task_id, _engine(request))


@router.get("/tasks/{task_id}/events", response_model=list[TaskEventOut])
def task_events(task_id: uuid.UUID, after_seq: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000),
                ctx: AuthContext = Depends(require_permissions("tasks:read")),
                db: Session = Depends(get_tenant_db)) -> list[TaskEventOut]:
    return service.events(db, ctx, task_id, after_seq=after_seq, limit=limit)


@router.get("/tasks/{task_id}/events/stream")
def task_event_stream(task_id: uuid.UUID, request: Request, after_seq: int = Query(0, ge=0),
                      ctx: AuthContext = Depends(require_permissions("tasks:read")),
                      db: Session = Depends(get_tenant_db)) -> Response:
    task = service.get_task(db, ctx, task_id)  # authz + tenant check BEFORE streaming
    tenant_id, tid = task.tenant_id, task.id
    last = after_seq
    hdr = request.headers.get("last-event-id")
    if hdr:
        try:
            last = max(last, int(hdr))
        except ValueError as exc:
            raise BadRequest("Last-Event-ID must be an integer") from exc
    factory = request.app.state.session_factory
    db.commit()  # release the request session; the generator opens its own

    def gen() -> Iterator[str]:
        cursor = last
        quiet_since = time.monotonic()
        while True:
            with db_lock(factory), session_scope(factory, tenant_id=tenant_id) as s:
                evs = service.events_after(s, tenant_id, tid, cursor, 500)
                row = service.get_task(s, ctx, tid)
                terminal = not evs and row.status in TERMINAL
            for e in evs:
                cursor = e.seq
                yield sse_event(e.type, e.data, id=e.seq)
            if evs:
                quiet_since = time.monotonic()
            if terminal:
                yield sse_event("end", {})
                return
            if time.monotonic() - quiet_since >= HEARTBEAT_SECONDS:
                quiet_since = time.monotonic()
                yield sse_comment("ping")
            if not evs:
                time.sleep(STREAM_POLL_SECONDS)

    return sse_response(gen())


