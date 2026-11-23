"""Upload service: validate -> sniff -> scan -> store (quarantine if suspicious) -> optionally ingest into memory.

Security/memory services are resolved lazily (same/lower layers, may be absent in a degraded deployment). If the
injection scanner is unavailable, text-bearing uploads fail closed with 503 rather than being stored unscanned.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import os
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..config import Settings
from ..contracts.common import AuthContext
from ..contracts.conversations import ALLOWED_UPLOAD_TYPES, UploadOut
from ..contracts.object_storage import Namespace
from ..errors import (
    Forbidden,
    InjectionBlocked,
    NotFound,
    PayloadTooLarge,
    PolicyDenied,
    Unavailable,
    UnsupportedMedia,
    ValidationFailed,
)
from ..ids import new_id
from ..observability import metrics
from ..pagination import paginate
from ..registry import get_service
from . import sniff
from .models import Upload

log = logging.getLogger(__name__)

_settings: Settings | None = None


def configure(settings: Settings) -> None:
    """Called by hooks.install so cross-module callers can use the contract signatures without passing settings."""
    global _settings
    _settings = settings


def _cfg(settings: Settings | None) -> Settings:
    s = settings or _settings
    if s is None:
        raise Unavailable("Uploads service is not configured")
    return s


PURPOSES = ("chat_attachment", "knowledge")
READ_ALL_PERMISSION = "chat:read_all"


def _resolve(module: str) -> Any:
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise Unavailable(f"Required service '{module}' is unavailable") from exc


def _scan(db: Session, ctx: AuthContext, text: str) -> str:
    """Return verdict string (clean|suspicious|blocked) from the security scanner."""
    sec = _resolve("aurora.security.service")
    return str(sec.scan_text(db, ctx, text, "upload").verdict.value)


def uploads_root(settings: Settings) -> Path:
    return (Path(settings.data_dir) / "uploads").resolve()


def _to_out(row: Upload) -> UploadOut:
    return UploadOut.model_validate(row)


def _can_see_all(ctx: AuthContext) -> bool:
    return ctx.can(READ_ALL_PERMISSION)


def _load(db: Session, ctx: AuthContext, upload_id: uuid.UUID, *, write: bool = False) -> Upload:
    row = db.execute(select(Upload).where(Upload.id == upload_id, Upload.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None or (row.user_id != ctx.user_id and (write or not _can_see_all(ctx))):
        raise NotFound("Upload not found")  # same answer for foreign/nonexistent: no existence oracle
    return row


def _path_for(settings: Settings, row: Upload) -> Path:
    root = uploads_root(settings)
    p = (root / row.storage_rel).resolve()
    if root not in p.parents:  # defence in depth against a tampered row
        raise Forbidden("Invalid storage path")
    return p


OBJ_PREFIX = "obj:"  # storage_rel of rows whose blob lives in the object store (checksum + tenant prefix)


def _is_obj(row: Upload) -> bool:
    return row.storage_rel.startswith(OBJ_PREFIX)


def _obj_store() -> Any:
    store = get_service("object_store")
    if store is None:
        raise Unavailable("Object storage is unavailable; this upload is stored there")
    return store


def _obj_id(row: Upload) -> uuid.UUID:
    return uuid.UUID(row.storage_rel[len(OBJ_PREFIX):])


def _cache_path(settings: Settings, row: Upload) -> Path:
    return uploads_root(settings) / ".cache" / str(row.tenant_id) / str(row.id)


def _read_bytes(db: Session, row: Upload, settings: Settings) -> bytes:
    if _is_obj(row):
        return bytes(_obj_store().get(db, row.tenant_id, _obj_id(row)))  # sha256 verified by the store
    return _path_for(settings, row).read_bytes()


def _materialize(db: Session, row: Upload, settings: Settings) -> Path:
    """Verified temp copy for file-based responses; removed by delete_upload (and safe to re-create)."""
    dest = _cache_path(settings, row)
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = _read_bytes(db, row, settings)
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return dest


def get_for_ctx(db: Session, ctx: AuthContext, upload_id: uuid.UUID, *, settings: Settings | None = None) -> tuple[UploadOut, Path]:
    row = _load(db, ctx, upload_id)
    cfg = _cfg(settings)
    return _to_out(row), (_materialize(db, row, cfg) if _is_obj(row) else _path_for(cfg, row))


def read_text(db: Session, ctx: AuthContext, upload_id: uuid.UUID, max_chars: int = 8000, *,
              settings: Settings | None = None) -> str:
    """Extracted text for use as *untrusted data* in a prompt. Suspicious (quarantined) uploads are refused."""
    row = _load(db, ctx, upload_id)
    if row.scan_verdict != "clean":
        raise PolicyDenied("Upload is quarantined and cannot be attached", details={"scan_verdict": row.scan_verdict})
    data = _read_bytes(db, row, _cfg(settings))
    text = sniff.extract_text(data, row.content_type)
    if text is None:
        raise ValidationFailed("No text can be extracted from this upload", details={"content_type": row.content_type})
    return text[: max(0, max_chars)]


def read_bounded(stream: Any, limit: int) -> bytes:
    """Read a binary file-like object, aborting once `limit` bytes are exceeded."""
    buf = bytearray()
    while True:
        chunk = stream.read(64 * 1024)
        if not chunk:
            return bytes(buf)
        buf += chunk
        if len(buf) > limit:
            raise PayloadTooLarge(f"File exceeds the {limit // (1024 * 1024)} MB upload limit",
                                  details={"max_bytes": limit})


def _ingest(db: Session, ctx: AuthContext, row: Upload, text: str) -> list[str]:
    mem = _resolve("aurora.memory.service")
    from ..contracts.memory import MemoryCreate, RecordKind, SourceRef, Verification
    ids: list[str] = []
    chunks = sniff.chunk_text(text)
    for i, chunk in enumerate(chunks):
        rec = mem.create_record(db, ctx, MemoryCreate(
            content=chunk, kind=RecordKind.document_chunk,
            source=SourceRef(type="upload", ref=str(row.id), note=row.filename),
            verification=Verification.unverified, tags=["upload"],
            metadata={"upload_id": str(row.id), "chunk": i, "chunks": len(chunks), "sha256": row.sha256}))
        ids.append(str(rec.id))
    return ids


def create_upload(db: Session, ctx: AuthContext, *, settings: Settings, filename: str | None, data: bytes,
                  purpose: str = "chat_attachment") -> UploadOut:
    if purpose not in PURPOSES:
        raise ValidationFailed("Invalid purpose", details={"allowed": list(PURPOSES)})
    if not data:
        raise ValidationFailed("File is empty")
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLarge(f"File exceeds the {settings.max_upload_mb} MB upload limit",
                              details={"max_bytes": settings.max_upload_bytes})
    name = sniff.sanitize_filename(filename)
    ctype = sniff.sniff_type(data, name)
    if ctype is None:
        raise UnsupportedMedia("File content is not an allowed type or does not match its extension",
                               details={"allowed": {k: list(v) for k, v in ALLOWED_UPLOAD_TYPES.items()}})

    text = sniff.extract_text(data, ctype)
    if text is not None:
        verdict = _scan(db, ctx, text)
    elif ctype == "application/pdf":
        verdict = "suspicious"  # cannot be scanned without an extractor: quarantine rather than trust
    else:
        verdict = "clean"  # images are never converted to text or put in prompts
    if verdict == "blocked":
        metrics.inc("uploads_rejected_total", reason="injection_blocked")
        raise InjectionBlocked("Upload rejected: content looks like a prompt-injection attempt")

    if purpose == "knowledge" and verdict == "clean" and not text:
        raise ValidationFailed("No text can be extracted from this file, so it cannot be added to knowledge",
                               details={"content_type": ctype})

    uid = new_id()
    store = get_service("object_store")
    obj_id: uuid.UUID | None = None
    dest: Path | None = None
    if store is not None:
        obj = store.put(db, ctx.tenant_id, Namespace.uploads, name, data, content_type=ctype, created_by=ctx.user_id)
        obj_id = obj.id
        rel = f"{OBJ_PREFIX}{obj.id}"
    else:
        rel = f"{ctx.tenant_id}/{'quarantine/' if verdict != 'clean' else ''}{uid}"
        dest = uploads_root(settings) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    try:
        row = Upload(id=uid, tenant_id=ctx.tenant_id, user_id=ctx.user_id, filename=name, content_type=ctype,
                     size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), purpose=purpose,
                     scan_verdict=verdict, text_preview=(text[: sniff.PREVIEW_CHARS] if text and verdict == "clean" else None),
                     storage_rel=rel, memory_record_ids=[])
        db.add(row)
        db.flush()
        if purpose == "knowledge" and verdict == "clean" and text:
            row.memory_record_ids = _ingest(db, ctx, row, text)
        audit.record(db, ctx, "upload.create", resource_type="upload", resource_id=row.id,
                     details={"size_bytes": row.size_bytes, "sha256": row.sha256, "content_type": ctype,
                              "scan_verdict": verdict, "purpose": purpose,
                              "memory_records": len(row.memory_record_ids)})
        db.flush()
    except Exception:
        if dest is not None:
            dest.unlink(missing_ok=True)  # never leave an orphan file behind a failed row/ingest
        elif store is not None and obj_id is not None:
            try:
                store.delete(db, ctx.tenant_id, obj_id)
            except Exception:  # noqa: BLE001 - best effort; the surrounding transaction rolls the row back anyway
                log.warning("could not remove orphan object %s", obj_id)
        raise
    metrics.inc("uploads_created_total", verdict=verdict)
    return _to_out(row)


def list_uploads(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                 purpose: str | None) -> tuple[list[UploadOut], str | None]:
    stmt = select(Upload).where(Upload.tenant_id == ctx.tenant_id)
    if not _can_see_all(ctx):
        stmt = stmt.where(Upload.user_id == ctx.user_id)
    if purpose:
        stmt = stmt.where(Upload.purpose == purpose)
    rows, nxt = paginate(db, stmt, Upload, limit=limit, cursor=cursor)
    return [_to_out(r) for r in rows], nxt


def delete_upload(db: Session, ctx: AuthContext, upload_id: uuid.UUID, *, settings: Settings) -> Path:
    """Delete the row; returns the file path, which the caller unlinks AFTER committing."""
    row = _load(db, ctx, upload_id, write=True)  # read_all widens visibility only; deletes are owner-only
    cfg = _cfg(settings)
    path = _cache_path(cfg, row) if _is_obj(row) else _path_for(cfg, row)
    deleted = 0
    if row.memory_record_ids:
        mem = _resolve("aurora.memory.service")
        for rid in row.memory_record_ids:
            try:
                mem.delete_record(db, ctx, uuid.UUID(str(rid)))
                deleted += 1
            except NotFound:
                pass  # already removed by the user; nothing left to clean
    audit.record(db, ctx, "upload.delete", resource_type="upload", resource_id=row.id,
                 details={"sha256": row.sha256, "linked_memory_records": len(row.memory_record_ids),
                          "memory_records_deleted": deleted})
    if _is_obj(row):
        _obj_store().delete(db, row.tenant_id, _obj_id(row), actor_id=ctx.user_id)
    db.delete(row)
    db.flush()
    return path
