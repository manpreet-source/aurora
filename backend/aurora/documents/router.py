"""documents routes (docs/CONTRACT.md, documents table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.documents import ChunkOut, DocHitOut, DocIngestIn, DocSearchIn, DocumentOut
from ..deps import get_tenant_db, require_permissions
from ..idempotency import IdempotencyGuard
from . import service

router = APIRouter(tags=["documents"])
_read = require_permissions("documents:read")
_write = require_permissions("documents:write")


def _engine(request: Request) -> object:
    return getattr(request.app.state, "workflow_engine", None)


@router.post("/documents", response_model=DocumentOut, status_code=202)
def ingest(body: DocIngestIn, request: Request, ctx: AuthContext = Depends(_write),
           db: Session = Depends(get_tenant_db)) -> JSONResponse:
    guard = IdempotencyGuard(db, ctx, request, body.model_dump_json())
    if guard.replay is not None:
        return guard.replay
    out = service.submit(db, ctx, body, _engine(request))
    resp = guard.store(202, out.model_dump(mode="json"))
    db.commit()
    return resp


@router.get("/documents", response_model=Page[DocumentOut])
def list_documents(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: str | None = None,
                   collection: str | None = Query(None, max_length=80), q: str | None = Query(None, max_length=300),
                   ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[DocumentOut]:
    items, nxt = service.list_documents(db, ctx, limit=limit, cursor=cursor, status=status,
                                        collection=collection, q=q)
    return Page[DocumentOut](items=items, next_cursor=nxt)


@router.post("/documents/search", response_model=list[DocHitOut])
def search(body: DocSearchIn, ctx: AuthContext = Depends(_read),
           db: Session = Depends(get_tenant_db)) -> list[DocHitOut]:
    return service.search(db, ctx, body)


@router.get("/documents/{id}", response_model=DocumentOut)
def get_document(id: uuid.UUID, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> DocumentOut:
    return service.get_document(db, ctx, id)


@router.get("/documents/{id}/chunks", response_model=Page[ChunkOut])
def list_chunks(id: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ChunkOut]:
    items, nxt = service.list_chunks(db, ctx, id, limit=limit, cursor=cursor)
    return Page[ChunkOut](items=items, next_cursor=nxt)


@router.post("/documents/{id}/reingest", response_model=DocumentOut, status_code=202)
def reingest(id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_write),
             db: Session = Depends(get_tenant_db)) -> DocumentOut:
    return service.reingest(db, ctx, id, _engine(request))


@router.delete("/documents/{id}", status_code=204)
def delete_document(id: uuid.UUID, ctx: AuthContext = Depends(_write),
                    db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_document(db, ctx, id)
    return Response(status_code=204)
