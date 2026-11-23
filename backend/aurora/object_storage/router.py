"""Object storage routes (see docs/CONTRACT.md, object_storage table)."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, Query, Response
from fastapi import Path as PathParam
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.object_storage import (
    Namespace,
    PutObjectIn,
    StorageObjectOut,
    StorageStatusOut,
    StorageVerifyOut,
)
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(prefix="/storage", tags=["object_storage"])
_read = require_permissions("storage:read")
_manage = require_permissions("storage:manage")


@router.get("/status", response_model=StorageStatusOut)
def status(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> StorageStatusOut:
    return service.get_service().status(db, ctx)


@router.get("/objects", response_model=Page[StorageObjectOut])
def list_objects(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, namespace: Namespace | None = None,
                 ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[StorageObjectOut]:
    items, nxt = service.get_service().list_objects(db, ctx, limit=limit, cursor=cursor, namespace=namespace)
    return Page[StorageObjectOut](items=items, next_cursor=nxt)


@router.post("/objects", response_model=StorageObjectOut, status_code=201)
def put_object(body: PutObjectIn, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> StorageObjectOut:
    out = service.get_service().put_api(db, ctx, body)
    db.commit()  # same thread as audit.record: its per-tenant lock is released at commit
    return out


@router.post("/verify", response_model=StorageVerifyOut)
def verify(ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> StorageVerifyOut:
    out = service.get_service().verify(db, ctx)
    db.commit()
    return out


@router.get("/objects/{id}", response_model=StorageObjectOut)
def get_object(object_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> StorageObjectOut:
    return service.get_service().meta(db, ctx, object_id)


@router.get("/objects/{id}/download")
def download(object_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_read),
             db: Session = Depends(get_tenant_db)) -> Response:
    meta, data = service.get_service().download(db, ctx, object_id)
    fname = re.sub(r"[^A-Za-z0-9._ -]", "_", meta.name)
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"',
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/objects/{id}", status_code=204)
def delete_object(object_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> Response:
    service.get_service().delete_api(db, ctx, object_id)
    db.commit()
    return Response(status_code=204)
