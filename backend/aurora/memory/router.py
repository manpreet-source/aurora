"""Memory routes (docs/CONTRACT.md, memory table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Ok, Page
from ..contracts.memory import (
    MemoryCreate,
    MemoryRecordOut,
    MemoryStats,
    MemoryUpdate,
    SearchHitOut,
    SearchIn,
    VerifyIn,
)
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["memory"])
_read = require_permissions("memory:read")
_write = require_permissions("memory:write")
_manage = require_permissions("memory:manage")


@router.post("/memory/records", response_model=MemoryRecordOut, status_code=201)
def create_record(body: MemoryCreate, request: Request, ctx: AuthContext = Depends(_write),
                  db: Session = Depends(get_tenant_db)) -> JSONResponse:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out, created = service.create_record_ex(db, ctx, body)
    resp = guard.store(201, out.model_dump(mode="json"))
    if not created:
        resp.headers["X-Memory-Deduplicated"] = "true"  # identical content already stored by this user
    return resp


@router.get("/memory/records", response_model=Page[MemoryRecordOut])
def list_records(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, kind: str | None = None,
                 verification: str | None = None, status: str | None = None, tag: str | None = None,
                 q: str | None = Query(None, max_length=500), ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> Page[MemoryRecordOut]:
    items, nxt = service.list_records(db, ctx, limit=limit, cursor=cursor, kind=kind, verification=verification,
                                      status=status, tag=tag, q=q)
    return Page[MemoryRecordOut](items=items, next_cursor=nxt)


@router.get("/memory/records/{id}", response_model=MemoryRecordOut)
def get_record(id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> MemoryRecordOut:
    return service.get_record(db, ctx, id)


@router.patch("/memory/records/{id}", response_model=MemoryRecordOut)
def update_record(id: uuid.UUID, body: MemoryUpdate, ctx: AuthContext = Depends(_write),
                  db: Session = Depends(get_tenant_db)) -> MemoryRecordOut:
    return service.update_record(db, ctx, id, body)


@router.delete("/memory/records/{id}", status_code=204)
def delete_record(id: uuid.UUID, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_record(db, ctx, id)
    return Response(status_code=204)


@router.post("/memory/records/{id}/verify", response_model=MemoryRecordOut)
def verify_record(id: uuid.UUID, body: VerifyIn, ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> MemoryRecordOut:
    return service.verify_record(db, ctx, id, body)


@router.post("/memory/records/{id}/release", response_model=MemoryRecordOut)
def release_record(id: uuid.UUID, ctx: AuthContext = Depends(_manage),
                   db: Session = Depends(get_tenant_db)) -> MemoryRecordOut:
    return service.release_record(db, ctx, id)


@router.post("/memory/search", response_model=list[SearchHitOut])
def search(body: SearchIn, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[SearchHitOut]:
    return service.search(db, ctx, body)


@router.get("/memory/stats", response_model=MemoryStats)
def stats(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> MemoryStats:
    return service.stats(db, ctx)


@router.post("/memory/purge-expired", response_model=Ok)
def purge_expired(ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> Ok:
    service.purge_expired(db, ctx)
    return Ok()
