"""object_storage contract: pluggable blob store (local filesystem + S3-compatible) with checksums + tenant prefix."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class StorageBackend(StrEnum):
    local = "local"
    s3 = "s3"  # S3-compatible; SigV4; tested only against a local stub => Availability.unverified


class Namespace(StrEnum):
    """Logical areas. Key layout (enforced by the module): `<tenant_id>/<namespace>/<object_id>[/<name>]`."""

    uploads = "uploads"
    documents = "documents"
    artifacts = "artifacts"  # sandbox / innovation artifacts
    checkpoints = "checkpoints"  # training checkpoints
    reports = "reports"
    backups = "backups"
    misc = "misc"


class StorageObjectOut(Schema):
    id: uuid.UUID
    namespace: Namespace
    name: str
    key: str  # tenant-prefixed storage key (never includes secrets)
    size: int
    sha256: str
    content_type: str
    backend: StorageBackend
    created_by: uuid.UUID | None = None
    created_at: datetime


class StorageStatusOut(Schema):
    backend: StorageBackend
    availability: Availability
    s3_configured: bool = False
    s3_verified_live: bool = False  # always False unless a real endpoint was exercised
    objects: int = 0
    bytes: int = 0
    detail: str = ""


class PutObjectIn(RequestSchema):
    namespace: Namespace = Namespace.misc
    name: str = Field(min_length=1, max_length=200)  # sanitised; no path components
    content_base64: str = Field(max_length=14_000_000)
    content_type: str = "application/octet-stream"


class StorageVerifyOut(Schema):
    checked: int
    corrupt: list[uuid.UUID]
    missing: list[uuid.UUID]
    ok: bool
