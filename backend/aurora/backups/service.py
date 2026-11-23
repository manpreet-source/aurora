"""Backup service. SQLite is fully implemented; Postgres is reported unavailable/unverified (scripts only).

Backups are INSTANCE-level snapshots of the whole database file (all tenants); records and permissions are per tenant.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..config import Settings, get_settings_cached
from ..contracts.backups import (
    BackupCreateIn,
    BackupKind,
    BackupOut,
    BackupStatus,
    BackupVerifyOut,
    RestoreIn,
    RestoreOut,
    RetentionIn,
    RetentionOut,
    RotateOut,
)
from ..contracts.common import AuthContext, Availability, Page
from ..contracts.security import Decision
from ..errors import ApprovalRequired, BadRequest, Conflict, Forbidden, NotFound, PolicyDenied, Unavailable
from ..pagination import paginate
from ..registry import emit
from ..security import service as security
from . import crypto, sqlite_ops
from .models import BackupRecord, BackupRetention

log = logging.getLogger("aurora.backups")

_settings: Settings | None = None


def configure(settings: Settings) -> None:
    global _settings
    _settings = settings


def cfg() -> Settings:
    return _settings or get_settings_cached()


def _dir(settings: Settings, sub: str = "") -> Path:
    p = settings.backups_path / sub if sub else settings.backups_path
    p.mkdir(parents=True, exist_ok=True)
    return p


def _get(db: Session, ctx: AuthContext, backup_id: uuid.UUID) -> BackupRecord:
    row = db.execute(select(BackupRecord).where(BackupRecord.id == backup_id,
                                                BackupRecord.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Backup not found")
    return row


def _file(settings: Settings, row: Any) -> Path:
    if row.status == BackupStatus.deleted.value or not row.file_name:
        raise Conflict("Backup file is not available", code="backup_unavailable")
    path = (settings.backups_path / row.file_name).resolve()
    if settings.backups_path.resolve() not in path.parents:
        raise BadRequest("Invalid backup path")
    if not path.is_file():
        raise Conflict("Backup file is missing on disk", code="backup_unavailable")
    return path


def _out(row: Any) -> BackupOut:
    """Backups are whole-instance snapshots: never expose platform-wide row counts to a tenant caller."""
    out = BackupOut.model_validate(row)
    out.table_counts = {}
    return out


def get_backup(db: Session, ctx: AuthContext, backup_id: uuid.UUID) -> BackupOut:
    return _out(_get(db, ctx, backup_id))


def list_backups(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                 status: str | None) -> Page[BackupOut]:
    stmt = select(BackupRecord).where(BackupRecord.tenant_id == ctx.tenant_id)
    stmt = stmt.where(BackupRecord.status == status) if status else stmt.where(
        BackupRecord.status != BackupStatus.deleted.value)
    rows, nxt = paginate(db, stmt, BackupRecord, limit=limit, cursor=cursor)
    return Page[BackupOut](items=[_out(r) for r in rows], next_cursor=nxt)


# ------------------------------------------------------------------ create

def _postgres_unavailable(db: Session) -> tuple[Availability, str]:
    engine = cast("Engine", db.get_bind())
    if engine.dialect.name != "postgresql":
        return Availability.unavailable, "The database is not PostgreSQL; no Postgres backup can be taken here."
    if shutil.which("pg_dump") is None:
        return Availability.unavailable, "pg_dump is not installed on this host."
    return Availability.unverified, ("Postgres backups run via scripts/backup_postgres.sh (unverified: never "
                                     "exercised against a real server); the API does not shell out to pg_dump.")


def create_backup(db: Session, ctx: AuthContext, body: BackupCreateIn, *, settings: Settings | None = None,
                  check_policy: bool = True) -> BackupOut:
    settings = settings or cfg()
    if check_policy:
        security.require_allowed(db, ctx, "backup.create", context={"kind": body.kind.value})
    bid = uuid.uuid4()
    row = BackupRecord(id=bid, tenant_id=ctx.tenant_id, label=body.label, kind=body.kind.value,
                       status=BackupStatus.running.value, encrypted=body.encrypt, created_by=ctx.user_id)
    if body.kind != BackupKind.sqlite:
        avail, why = _postgres_unavailable(db)
        row.status, row.availability, row.error, row.encrypted = BackupStatus.failed.value, avail.value, why, False
        db.add(row)
        db.flush()
        audit.record(db, ctx, "backup.create", resource_type="backup", resource_id=bid, outcome="failure",
                     details={"kind": body.kind.value, "reason": why})
        return _out(row)
    engine = cast("Engine", db.get_bind())
    if not sqlite_ops.is_sqlite(engine):
        raise Unavailable("SQLite online backup requires a SQLite database; use the Postgres scripts",
                          code="backup_unavailable")
    db.add(row)
    db.commit()  # the snapshot must contain this backup's own record, and must not wait on our transaction
    out_dir = _dir(settings)
    name = f"{bid}.{'aurbk' if body.encrypt else 'db'}"
    try:
        with tempfile.TemporaryDirectory(dir=_dir(settings, "tmp")) as tmp:
            snap = Path(tmp) / "snapshot.db"
            sqlite_ops.snapshot(engine, snap)
            if not sqlite_ops.integrity_ok(snap):
                raise RuntimeError("snapshot failed PRAGMA integrity_check")
            counts = sqlite_ops.table_counts_file(snap)
            final = out_dir / name
            if body.encrypt:
                crypto.encrypt_file(snap, final, crypto.backup_fernet(settings))
            else:
                shutil.copyfile(snap, final)
        row.file_name, row.size_bytes, row.sha256 = name, final.stat().st_size, crypto.sha256_file(final)
        row.table_counts, row.status = counts, BackupStatus.completed.value
    except Exception as exc:  # noqa: BLE001 - recorded, never silently dropped
        log.exception("backup failed")
        row.status, row.error = BackupStatus.failed.value, f"{type(exc).__name__}: {exc}"[:500]
        (out_dir / name).unlink(missing_ok=True)
    db.flush()
    ok = row.status == BackupStatus.completed.value
    audit.record(db, ctx, "backup.create", resource_type="backup", resource_id=bid,
                 outcome="success" if ok else "failure",
                 details={"kind": "sqlite", "encrypted": row.encrypted, "size_bytes": row.size_bytes,
                          "tables": len(row.table_counts or {}), "label": body.label})
    if ok:
        emit("backup.completed", {"tenant_id": str(ctx.tenant_id), "backup_id": str(bid), "kind": "sqlite"})
    return _out(row)


# ------------------------------------------------------------------ verify / restore

def _materialize(settings: Settings, row: Any, dest: Path) -> None:
    """Decrypt (or copy) the stored file to `dest`, after checking its sha256."""
    src = _file(settings, row)
    if row.sha256 and crypto.sha256_file(src) != row.sha256:
        raise Conflict("Backup file checksum mismatch (corrupted or tampered)", code="backup_corrupt")
    if row.encrypted:
        crypto.decrypt_file(src, dest, crypto.backup_fernet(settings))
    else:
        shutil.copyfile(src, dest)


def verify_backup(db: Session, ctx: AuthContext, backup_id: uuid.UUID, *,
                  settings: Settings | None = None) -> BackupVerifyOut:
    settings = settings or cfg()
    security.assert_not_stopped(db, ctx)
    row = _get(db, ctx, backup_id)
    if row.kind != BackupKind.sqlite.value or row.status not in (BackupStatus.completed.value,
                                                                  BackupStatus.verified.value):
        raise Conflict("Only completed SQLite backups can be verified", details={"status": row.status})
    expected = {k: int(v) for k, v in (row.table_counts or {}).items()}
    detail, restored = "", {}
    mismatches: dict[str, tuple[int, int]] = {}
    ok = False
    with tempfile.TemporaryDirectory(dir=_dir(settings, "tmp")) as tmp:
        scratch = Path(tmp) / "verify.db"
        try:
            _materialize(settings, row, scratch)
            restored = sqlite_ops.table_counts_file(scratch)
            mismatches = sqlite_ops.diff_counts(expected, restored)
            intact = sqlite_ops.integrity_ok(scratch)
            ok = not mismatches and intact
            detail = "restored into a scratch database; row counts match" if ok else (
                "row counts differ" if mismatches else "integrity_check failed")
        except Conflict as exc:
            detail = exc.message
    if ok:
        row.status, row.verified_at = BackupStatus.verified.value, utcnow()
    db.flush()
    audit.record(db, ctx, "backup.verify", resource_type="backup", resource_id=backup_id,
                 outcome="success" if ok else "failure", details={"ok": ok, "mismatches": len(mismatches)})
    return BackupVerifyOut(backup_id=backup_id, ok=ok, expected_counts={}, restored_counts={},
                           mismatches={},  # platform-wide table names/counts are not tenant data
                           detail=detail)


def restore_backup(db: Session, ctx: AuthContext, backup_id: uuid.UUID, body: RestoreIn, *,
                   settings: Settings | None = None) -> RestoreOut:
    settings = settings or cfg()
    row = _get(db, ctx, backup_id)
    if row.kind != BackupKind.sqlite.value or row.status not in (BackupStatus.completed.value,
                                                                  BackupStatus.verified.value):
        raise Conflict("Only completed SQLite backups can be restored", details={"status": row.status})
    expected = {k: int(v) for k, v in (row.table_counts or {}).items()}
    if body.target == "scratch":
        security.assert_not_stopped(db, ctx)
        dest_dir = _dir(settings, "scratch")
        dest = dest_dir / f"{backup_id}-{utcnow().strftime('%Y%m%dT%H%M%S%f')}.db"
        try:
            _materialize(settings, row, dest)
        except Exception:
            dest.unlink(missing_ok=True)
            raise
        try:
            restored = sqlite_ops.table_counts_file(dest)
            ok = not sqlite_ops.diff_counts(expected, restored) and sqlite_ops.integrity_ok(dest)
        finally:
            dest.unlink(missing_ok=True)  # a decrypted full-instance DB must not linger on disk
        audit.record(db, ctx, "backup.restore", resource_type="backup", resource_id=backup_id,
                     outcome="success" if ok else "failure", details={"target": "scratch", "ok": ok})
        return RestoreOut(backup_id=backup_id, target="scratch", restored_path=None, restored_counts={},
                          ok=ok, detail="verified by restoring into a scratch file (deleted afterwards); "
                                        "the live database was not touched")
    return _restore_in_place(db, ctx, row, body, expected, settings)


_INPLACE_OPERATOR_ONLY_OVERRIDE = False  # only trusted operator tooling/tests may flip this


def _restore_in_place(db: Session, ctx: AuthContext, row: BackupRecord, body: RestoreIn, expected: dict[str, int],
                      settings: Settings) -> RestoreOut:
    # Instance-level, cross-tenant destructive operation: never reachable through tenant RBAC/approvals/STOP.
    if not _INPLACE_OPERATOR_ONLY_OVERRIDE:
        raise Forbidden("In-place restore replaces the whole instance database (all tenants) and is an operator-only "
                        "capability; it is disabled on the tenant API. Use scratch restore to verify a backup.",
                        code="operator_only")
    engine = cast("Engine", db.get_bind())
    if not sqlite_ops.is_sqlite(engine):
        raise Unavailable("In-place restore is only implemented for SQLite", code="backup_unavailable")
    rid = row.id
    resource, context = str(rid), {"target": "in_place"}
    stop = security.stop_state(db, ctx)
    if body.approval_id is None:
        if stop.active:
            raise Conflict("In-place restore needs an approval requested BEFORE engaging STOP: release STOP, request "
                           "the restore, have another user approve it, re-engage STOP and retry with approval_id",
                           code="approval_required")
        d = security.evaluate(db, ctx, "backup.restore", resource, context)
        db.commit()
        if d.decision == Decision.deny:
            raise PolicyDenied("Action denied by policy", details={"reasons": d.reasons})
        raise ApprovalRequired("In-place restore requires human approval and an engaged STOP",
                               details={"approval_id": str(d.approval_id), "action": "backup.restore",
                                        "next": "approve, engage STOP, then retry with approval_id"})
    if not stop.active:
        raise Conflict("STOP must be engaged before an in-place restore", code="stop_required")
    # Copy everything needed into plain values BEFORE the approval is spent: consume_approval() expires the session, and
    # touching ORM attributes afterwards would reopen a write transaction that blocks the overwrite below.
    cols = [c.key for c in BackupRecord.__table__.columns]
    meta = {k: getattr(row, k) for k in cols}
    plain = SimpleNamespace(**meta)
    keep = [{k: getattr(r, k) for k in cols} for r in db.execute(select(BackupRecord)).scalars()
            if r.status != BackupStatus.deleted.value]
    security.consume_approval(db, ctx, body.approval_id, "backup.restore", resource=resource, context=context)
    db.commit()
    db.close()  # release the connection; no ORM access to expired state until the overwrite is done
    pre = _dir(settings, "pre_restore") / f"{rid}-{utcnow().strftime('%Y%m%dT%H%M%S%f')}.db"
    with tempfile.TemporaryDirectory(dir=_dir(settings, "tmp")) as tmp:
        scratch = Path(tmp) / "restore.db"
        _materialize(settings, plain, scratch)
        if sqlite_ops.diff_counts(expected, sqlite_ops.table_counts_file(scratch)) \
                or not sqlite_ops.integrity_ok(scratch):
            raise Conflict("Backup failed pre-restore verification; live database untouched", code="backup_corrupt")
        sqlite_ops.snapshot(engine, pre)  # reversible: copy of the state we are about to overwrite
        sqlite_ops.overwrite_live(engine, scratch)
    restored = sqlite_ops.table_counts_engine(engine)
    mism = sqlite_ops.diff_counts(expected, restored)
    # Backup metadata is instance bookkeeping, not restorable data: re-assert every known backup record (the one used
    # and any taken later) so no stored file is orphaned by the overwrite.
    for vals in keep:
        db.merge(BackupRecord(**vals))
    db.flush()
    audit.record(db, ctx, "backup.restore", resource_type="backup", resource_id=rid,
                 outcome="success" if not mism else "failure",
                 details={"target": "in_place", "approval_id": str(body.approval_id), "mismatches": len(mism)})
    return RestoreOut(backup_id=rid, target="in_place", restored_path=None, restored_counts=restored,
                      ok=not mism, detail=f"live database replaced; previous state saved to {pre.name} "
                                          "(note: records created after this backup are gone)")


# ------------------------------------------------------------------ delete / retention / rotate

def _remove(settings: Settings, row: BackupRecord) -> None:
    if row.file_name:
        (settings.backups_path / row.file_name).unlink(missing_ok=True)
    row.status, row.file_name = BackupStatus.deleted.value, None


def delete_backup(db: Session, ctx: AuthContext, backup_id: uuid.UUID, *, settings: Settings | None = None) -> None:
    settings = settings or cfg()
    row = _get(db, ctx, backup_id)
    if row.status == BackupStatus.deleted.value:
        raise NotFound("Backup not found")
    security.require_allowed(db, ctx, "backup.delete", resource=str(backup_id))
    _remove(settings, row)
    audit.record(db, ctx, "backup.delete", resource_type="backup", resource_id=backup_id)


def get_retention(db: Session, ctx: AuthContext, *, settings: Settings | None = None) -> RetentionOut:
    settings = settings or cfg()
    r = db.execute(select(BackupRetention).where(BackupRetention.tenant_id == ctx.tenant_id)).scalars().first()
    if r is None:
        return RetentionOut(keep_last=max(1, settings.backup_retention_keep_last), keep_days=None)
    return RetentionOut(keep_last=r.keep_last, keep_days=r.keep_days)


def set_retention(db: Session, ctx: AuthContext, body: RetentionIn) -> RetentionOut:
    def _row() -> BackupRetention | None:
        return db.execute(select(BackupRetention).where(BackupRetention.tenant_id == ctx.tenant_id)).scalars().first()

    r = _row()
    if r is None:
        try:
            with db.begin_nested():
                r = BackupRetention(tenant_id=ctx.tenant_id, keep_last=body.keep_last, keep_days=body.keep_days)
                db.add(r)
                db.flush()
        except IntegrityError:  # a concurrent request created the singleton first: update that row
            r = _row()
            if r is None:
                raise
    if r.keep_last != body.keep_last or r.keep_days != body.keep_days:
        r.keep_last, r.keep_days = body.keep_last, body.keep_days
    db.flush()
    audit.record(db, ctx, "backup.retention.update", resource_type="backup_retention", resource_id=r.id,
                 details={"keep_last": body.keep_last, "keep_days": body.keep_days})
    return RetentionOut(keep_last=r.keep_last, keep_days=r.keep_days)


def plan_rotation(db: Session, ctx: AuthContext, settings: Settings) -> tuple[list[BackupRecord], int]:
    """Keep the newest `keep_last` usable backups plus anything younger than `keep_days`; the rest is rotated out."""
    pol = get_retention(db, ctx, settings=settings)
    rows = list(db.execute(select(BackupRecord).where(
        BackupRecord.tenant_id == ctx.tenant_id,
        BackupRecord.status.in_([BackupStatus.completed.value, BackupStatus.verified.value]))
        .order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())).scalars())
    cutoff = utcnow() - timedelta(days=pol.keep_days) if pol.keep_days else None
    doomed = [r for i, r in enumerate(rows) if i >= pol.keep_last and (cutoff is None or r.created_at < cutoff)]
    return doomed, len(rows) - len(doomed)


def rotate(db: Session, ctx: AuthContext, *, settings: Settings | None = None) -> RotateOut:
    settings = settings or cfg()
    doomed, kept = plan_rotation(db, ctx, settings)
    if doomed:  # deletion is policy-gated (approval bound to the exact set of backups)
        security.require_allowed(db, ctx, "backup.delete", resource="rotate",
                                 context={"ids": sorted(str(r.id) for r in doomed)})
        for r in doomed:
            _remove(settings, r)
    ids: list[Any] = [r.id for r in doomed]
    audit.record(db, ctx, "backup.rotate", resource_type="backup", details={"deleted": len(ids), "kept": kept})
    return RotateOut(deleted=ids, kept=kept)
