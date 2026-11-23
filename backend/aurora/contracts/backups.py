"""backups contract: SQLite online backup (implemented, restore-tested), Postgres scripts (written, UNVERIFIED)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class BackupKind(StrEnum):
    sqlite = "sqlite"
    postgres = "postgres"  # scripts exist; availability = unverified/unavailable here


class BackupStatus(StrEnum):
    running = "running"
    completed = "completed"
    failed = "failed"
    verified = "verified"  # restore-tested into a scratch DB with matching row counts
    deleted = "deleted"


class BackupCreateIn(RequestSchema):
    label: str = Field(default="", max_length=120)
    kind: BackupKind = BackupKind.sqlite
    encrypt: bool = True  # Fernet (cryptography); key derived from AURORA_ENCRYPTION_KEY/SECRET_KEY, never stored in the file


class BackupOut(Schema):
    id: uuid.UUID
    label: str
    kind: BackupKind
    status: BackupStatus
    encrypted: bool
    size_bytes: int | None = None
    sha256: str | None = None
    table_counts: dict[str, int] = Field(default_factory=dict)  # row counts at backup time (used to verify restore)
    availability: Availability = Availability.available
    error: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    verified_at: datetime | None = None


class BackupVerifyOut(Schema):
    backup_id: uuid.UUID
    ok: bool
    expected_counts: dict[str, int]
    restored_counts: dict[str, int]
    mismatches: dict[str, tuple[int, int]] = Field(default_factory=dict)
    detail: str = ""


class RestoreIn(RequestSchema):
    target: str = Field(default="scratch", pattern="^(scratch|in_place)$")  # scratch = new file, never touches live DB
    approval_id: uuid.UUID | None = None  # REQUIRED for in_place (action `backup.restore`), and STOP must be engaged


class RestoreOut(Schema):
    backup_id: uuid.UUID
    target: str
    restored_path: str | None = None
    restored_counts: dict[str, int]
    ok: bool
    detail: str = ""


class RetentionOut(Schema):
    keep_last: int = Field(ge=1)
    keep_days: int | None = None


class RetentionIn(RequestSchema):
    keep_last: int = Field(ge=1, le=1000)
    keep_days: int | None = Field(default=None, ge=1, le=3650)


class RotateOut(Schema):
    deleted: list[uuid.UUID]
    kept: int
