"""ObjectStore service: tenant-prefixed keys, sha256 recorded on write and verified on every read.

Implements `contracts.protocols.ObjectStore` and registers as the `object_store` service. S3 is never reported
`available`: it is `unverified` (stub-tested only) or `not_configured`.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
import uuid
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..config import Settings
from ..contracts.common import AuthContext, Availability
from ..contracts.object_storage import (
    Namespace,
    PutObjectIn,
    StorageBackend,
    StorageObjectOut,
    StorageStatusOut,
    StorageVerifyOut,
)
from ..errors import AppError, NotFound, PayloadTooLarge, Unavailable, ValidationFailed
from ..ids import new_id
from ..pagination import paginate
from .backends import BlobBackend, LocalBackend, S3Backend
from .models import StoredObject

log = logging.getLogger(__name__)

MAX_OBJECT_BYTES = 512 * 1024 * 1024
MAX_API_BYTES = 10 * 1024 * 1024
VERIFY_LIMIT = 1000
_CT_RE = re.compile(r"^[A-Za-z0-9!#$&^_.+-]{1,100}/[A-Za-z0-9!#$&^_.+-]{1,100}(;\s?[A-Za-z0-9=._ -]{1,100})?$")


class ChecksumMismatch(AppError):
    status_code, code = 500, "checksum_mismatch"


def sanitize_name(raw: str) -> str:
    base = re.split(r"[\\/]", raw.replace("\x00", ""))[-1].strip()
    base = re.sub(r"[^\w.\- ]", "_", base)[:200].strip()
    if not base or base in (".", "..") or set(base) <= {"."}:
        raise ValidationFailed("Invalid object name")
    return base


class ObjectStoreService:
    """One instance per app; holds settings and an optional httpx transport (tests inject a local S3 stub)."""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport

    # ---- backends -----------------------------------------------------------------------------------------------
    def s3_configured(self) -> bool:
        s = self.settings
        return bool(s.s3_endpoint_url and s.s3_bucket and s.s3_access_key_id and s.s3_secret_access_key)

    def backend_named(self, name: str) -> BlobBackend:
        if name == "local":
            return LocalBackend(self.settings.object_storage_path)
        if not self.s3_configured():
            raise Unavailable("S3 backend is not configured")
        s = self.settings
        assert s.s3_endpoint_url and s.s3_bucket and s.s3_access_key_id and s.s3_secret_access_key  # nosec B101 - internal invariant / type narrowing, not a security control
        return S3Backend(endpoint_url=s.s3_endpoint_url, bucket=s.s3_bucket, region=s.s3_region,
                         access_key=s.s3_access_key_id.get_secret_value(),
                         secret_key=s.s3_secret_access_key.get_secret_value(), path_style=s.s3_path_style,
                         transport=self.transport)

    def active_backend(self) -> BlobBackend:
        return self.backend_named(self.settings.object_storage_backend)

    # ---- ObjectStore protocol -----------------------------------------------------------------------------------
    def put(self, db: Session, tenant_id: uuid.UUID, namespace: Namespace, name: str, data: bytes, *,
            content_type: str = "application/octet-stream", created_by: uuid.UUID | None = None) -> StorageObjectOut:
        if len(data) > MAX_OBJECT_BYTES:
            raise PayloadTooLarge("Object exceeds the storage limit", details={"max_bytes": MAX_OBJECT_BYTES})
        ns = Namespace(namespace)
        safe = sanitize_name(name)
        ctype = content_type if _CT_RE.match(content_type or "") else "application/octet-stream"
        oid = new_id()
        key = f"{tenant_id}/{ns.value}/{oid}/{safe}"
        backend = self.active_backend()
        backend.put(key, data, ctype)
        try:
            row = StoredObject(id=oid, tenant_id=tenant_id, namespace=ns.value, name=safe, key=key, size=len(data),
                               sha256=hashlib.sha256(data).hexdigest(), content_type=ctype, backend=backend.name,
                               created_by=created_by)
            db.add(row)
            db.flush()
            audit.record(db, None, "storage.put", tenant_id=tenant_id, actor_id=created_by, resource_type="object",
                         resource_id=oid, details={"namespace": ns.value, "size": row.size, "sha256": row.sha256,
                                                   "backend": backend.name})
            db.flush()
        except Exception:
            backend.delete(key)  # never leave an orphan blob behind a failed row
            raise
        return StorageObjectOut.model_validate(row)

    def _row(self, db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID) -> StoredObject:
        row = db.execute(select(StoredObject).where(StoredObject.id == object_id,
                                                    StoredObject.tenant_id == tenant_id)).scalar_one_or_none()
        if row is None:
            raise NotFound("Object not found")
        return row

    def _read_verified(self, row: StoredObject) -> bytes:
        data = self.backend_named(row.backend).get(row.key)
        if len(data) != row.size or hashlib.sha256(data).hexdigest() != row.sha256:
            raise ChecksumMismatch("Stored object failed its checksum", details={"object_id": str(row.id)})
        return data

    def get(self, db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID) -> bytes:
        return self._read_verified(self._row(db, tenant_id, object_id))

    def delete(self, db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID, *, actor_id: uuid.UUID | None = None) -> None:
        row = self._row(db, tenant_id, object_id)
        backend = self.backend_named(row.backend)
        audit.record(db, None, "storage.delete", tenant_id=tenant_id, actor_id=actor_id, resource_type="object",
                     resource_id=row.id, details={"namespace": row.namespace, "sha256": row.sha256})
        key = row.key
        db.delete(row)
        db.flush()
        try:
            backend.delete(key)
        except AppError:
            log.warning("blob delete failed for object %s (row removed; blob orphaned)", object_id)

    # ---- API-facing ---------------------------------------------------------------------------------------------
    @staticmethod
    def _owned_row(row: StoredObject, ctx: AuthContext) -> StoredObject:
        """Uploads are per-user: others (without storage:manage) get 404, same as /uploads/{id}."""
        if row.namespace == Namespace.uploads.value and row.created_by != ctx.user_id \
                and not ctx.can("storage:manage"):
            raise NotFound("Object not found")
        return row

    def meta(self, db: Session, ctx: AuthContext, object_id: uuid.UUID) -> StorageObjectOut:
        return StorageObjectOut.model_validate(self._owned_row(self._row(db, ctx.tenant_id, object_id), ctx))

    def list_objects(self, db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                     namespace: Namespace | None) -> tuple[list[StorageObjectOut], str | None]:
        stmt = select(StoredObject).where(StoredObject.tenant_id == ctx.tenant_id)
        if namespace:
            stmt = stmt.where(StoredObject.namespace == namespace.value)
        if not ctx.can("storage:manage"):
            stmt = stmt.where((StoredObject.namespace != Namespace.uploads.value)
                              | (StoredObject.created_by == ctx.user_id))
        rows, nxt = paginate(db, stmt, StoredObject, limit=limit, cursor=cursor)
        return [StorageObjectOut.model_validate(r) for r in rows], nxt

    def put_api(self, db: Session, ctx: AuthContext, body: PutObjectIn) -> StorageObjectOut:
        try:
            data = base64.b64decode(body.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ValidationFailed("content_base64 is not valid base64") from None
        if len(data) > MAX_API_BYTES:
            raise PayloadTooLarge("Object exceeds the API upload limit", details={"max_bytes": MAX_API_BYTES})
        return self.put(db, ctx.tenant_id, body.namespace, body.name, data, content_type=body.content_type,
                        created_by=ctx.user_id)

    def download(self, db: Session, ctx: AuthContext, object_id: uuid.UUID) -> tuple[StorageObjectOut, bytes]:
        row = self._owned_row(self._row(db, ctx.tenant_id, object_id), ctx)
        return StorageObjectOut.model_validate(row), self._read_verified(row)

    def delete_api(self, db: Session, ctx: AuthContext, object_id: uuid.UUID) -> None:
        self.delete(db, ctx.tenant_id, object_id, actor_id=ctx.user_id)

    def verify(self, db: Session, ctx: AuthContext) -> StorageVerifyOut:
        rows = list(db.execute(select(StoredObject).where(StoredObject.tenant_id == ctx.tenant_id)
                               .order_by(StoredObject.created_at).limit(VERIFY_LIMIT)).scalars())
        corrupt: list[uuid.UUID] = []
        missing: list[uuid.UUID] = []
        for r in rows:
            try:
                self._read_verified(r)
            except NotFound:
                missing.append(r.id)
            except ChecksumMismatch:
                corrupt.append(r.id)
        audit.record(db, ctx, "storage.verify", resource_type="object",
                     details={"checked": len(rows), "corrupt": len(corrupt), "missing": len(missing)})
        return StorageVerifyOut(checked=len(rows), corrupt=corrupt, missing=missing, ok=not corrupt and not missing)

    def status(self, db: Session, ctx: AuthContext) -> StorageStatusOut:
        backend = StorageBackend(self.settings.object_storage_backend)
        n, total = db.execute(select(func.count(), func.coalesce(func.sum(StoredObject.size), 0))
                              .where(StoredObject.tenant_id == ctx.tenant_id)).one()
        configured = self.s3_configured()
        if backend == StorageBackend.local:
            avail, detail = Availability.available, "Local filesystem backend."
        elif configured:
            avail = Availability.unverified
            detail = "S3-compatible backend: SigV4 implemented and tested against a local stub only, never a live endpoint."
        else:
            avail, detail = Availability.not_configured, "S3 selected but endpoint, bucket or credentials are missing."
        return StorageStatusOut(backend=backend, availability=avail, s3_configured=configured, s3_verified_live=False,
                                objects=int(n), bytes=int(total), detail=detail)


_svc: ObjectStoreService | None = None


def configure(settings: Settings, transport: httpx.BaseTransport | None = None) -> ObjectStoreService:
    global _svc
    _svc = ObjectStoreService(settings, transport)
    return _svc


def get_service() -> ObjectStoreService:
    if _svc is None:
        raise Unavailable("Object storage is not configured")
    return _svc


def overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    st = get_service().status(db, ctx)
    return {"backend": st.backend.value, "objects": st.objects}
