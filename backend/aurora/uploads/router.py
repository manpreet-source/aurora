"""Upload routes (see docs/CONTRACT.md, uploads table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.common import AuthContext, Page
from ..contracts.conversations import UploadOut
from ..deps import get_settings, get_tenant_db, require_permissions
from ..errors import PayloadTooLarge
from . import service

router = APIRouter(prefix="/uploads", tags=["uploads"])
_perm = require_permissions("chat:use")


@router.post("", response_model=UploadOut, status_code=201)
def upload(request: Request, file: UploadFile = File(...), purpose: str = Form("chat_attachment"),
                 ctx: AuthContext = Depends(_perm), db: Session = Depends(get_tenant_db),
                 settings: Settings = Depends(get_settings)) -> UploadOut:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes + 64 * 1024:
        raise PayloadTooLarge(f"File exceeds the {settings.max_upload_mb} MB upload limit",
                              details={"max_bytes": settings.max_upload_bytes})
    data = service.read_bounded(file.file, settings.max_upload_bytes)
    out = service.create_upload(db, ctx, settings=settings, filename=file.filename, data=data, purpose=purpose)
    db.commit()  # same thread as audit.record: its per-tenant lock is thread-owned and released at commit
    return out


@router.get("", response_model=Page[UploadOut])
def list_uploads(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, purpose: str | None = None,
                 ctx: AuthContext = Depends(_perm), db: Session = Depends(get_tenant_db)) -> Page[UploadOut]:
    items, nxt = service.list_uploads(db, ctx, limit=limit, cursor=cursor, purpose=purpose)
    return Page[UploadOut](items=items, next_cursor=nxt)


@router.get("/{id}", response_model=UploadOut)
def get_upload(upload_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_perm), db: Session = Depends(get_tenant_db),
               settings: Settings = Depends(get_settings)) -> UploadOut:
    return service.get_for_ctx(db, ctx, upload_id, settings=settings)[0]


@router.get("/{id}/content")
def download(upload_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_perm), db: Session = Depends(get_tenant_db),
             settings: Settings = Depends(get_settings)) -> FileResponse:
    out, path = service.get_for_ctx(db, ctx, upload_id, settings=settings)
    return FileResponse(path, media_type="application/octet-stream", filename=out.filename,
                        content_disposition_type="attachment",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/{id}", status_code=204)
def delete(upload_id: uuid.UUID = PathParam(alias="id"), ctx: AuthContext = Depends(_perm), db: Session = Depends(get_tenant_db),
           settings: Settings = Depends(get_settings)) -> Response:
    path = service.delete_upload(db, ctx, upload_id, settings=settings)
    db.commit()  # see upload(): release the audit lock in the acquiring thread
    path.unlink(missing_ok=True)
    return Response(status_code=204)
