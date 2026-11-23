"""Memory service: CRUD, poisoning guard, retention, dedup, hybrid retrieval, tenant + per-user isolation.

Visibility: a record is visible to its creator and (if `shared`) to the whole tenant; `memory:manage` additionally
sees/administers every record of the tenant in list/get/verify/release/delete. Search and prompt retrieval NEVER widen
beyond "own + shared" (a manager's private notes of others do not leak into their prompts).
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import timedelta
from typing import Any

import numpy as np
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.memory import (
    EMBEDDING_MODEL,
    MemoryCreate,
    MemoryRecordOut,
    MemoryStats,
    MemoryUpdate,
    RecordStatus,
    RetentionPolicy,
    SearchHitOut,
    SearchIn,
    SourceRef,
    Verification,
    VerifyIn,
)
from ..contracts.security import ScanVerdict
from ..errors import Conflict, Forbidden, NotFound, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from . import guard, retrieval
from .embedding import embed, to_list
from .models import MemoryRecord, MemoryRecordVersion

SESSION_RETENTION_HOURS = 24  # no session concept in Phase 1: "session" retention = 24 h, documented, not hidden
MAX_CANDIDATES = 5000
_VER_RANK = {Verification.disputed: 0, Verification.unverified: 1, Verification.user_verified: 2,
             Verification.source_verified: 2}


# ------------------------------------------------------------------ helpers

def _can_manage(ctx: AuthContext) -> bool:
    return "*" in ctx.permissions or "memory:manage" in ctx.permissions


def _norm_hash(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text.casefold()).strip().encode()).hexdigest()


def _norm_tags(tags: list[str]) -> list[str]:
    out: list[str] = []
    for t in tags:
        t = t.strip().lower()
        if t and len(t) <= 40 and t not in out:
            out.append(t)
    return out


def _flat(tags: list[str]) -> str:
    return "|" + "|".join(tags) + "|" if tags else ""


def _clean_meta(meta: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in meta.items() if not str(k).startswith("_aurora")}


def _expiry(retention: RetentionPolicy, ttl_days: int | None) -> Any:
    now = utcnow()
    if retention == RetentionPolicy.ttl:
        if not ttl_days:
            raise ValidationFailed("ttl_days is required when retention is 'ttl'", details={"field": "ttl_days"})
        return now + timedelta(days=ttl_days)
    if retention == RetentionPolicy.session:
        return now + timedelta(hours=SESSION_RETENTION_HOURS)
    return None


def _is_expired(r: MemoryRecord) -> bool:
    return r.expires_at is not None and r.expires_at <= utcnow()


def to_out(r: MemoryRecord) -> MemoryRecordOut:
    status = RecordStatus(r.status)
    if status == RecordStatus.active and _is_expired(r):
        status = RecordStatus.expired
    meta = {**r.meta, "_aurora_guard": r.guard, "_aurora_version": r.version}
    return MemoryRecordOut(
        id=r.id, content=r.content, kind=r.kind, source=SourceRef(**r.source),  # type: ignore[arg-type]
        verification=r.verification, status=status, quarantine_reason=r.quarantine_reason,  # type: ignore[arg-type]
        trust_score=r.trust_score, retention=r.retention, expires_at=r.expires_at, tags=list(r.tags),  # type: ignore[arg-type]
        metadata=meta, shared=r.shared, created_by=r.created_by, created_at=r.created_at, updated_at=r.updated_at)


def _visible(stmt: Select[Any], ctx: AuthContext, *, manage_sees_all: bool) -> Select[Any]:
    stmt = stmt.where(MemoryRecord.tenant_id == ctx.tenant_id)
    if manage_sees_all and _can_manage(ctx):
        return stmt
    return stmt.where(or_(MemoryRecord.shared.is_(True), MemoryRecord.created_by == ctx.user_id))


def _get(db: Session, ctx: AuthContext, record_id: uuid.UUID, *, write: bool = False) -> MemoryRecord:
    r = db.execute(_visible(select(MemoryRecord).where(MemoryRecord.id == record_id), ctx,
                            manage_sees_all=True)).scalar_one_or_none()
    if r is None:
        raise NotFound("Memory record not found")
    if write and r.created_by != ctx.user_id and not _can_manage(ctx):
        raise Forbidden("Only the creator or a memory manager can change this record")
    return r


def _gate(db: Session, ctx: AuthContext, action: str, resource: str | None = None) -> None:
    security.require_allowed(db, ctx, action, resource)


def _scan(db: Session, ctx: AuthContext, text: str, ref: str | None) -> guard.GuardResult:
    out = security.scan_text(db, ctx, text, "memory", ref)
    return guard.evaluate(text, out.verdict if out.verdict else ScanVerdict.clean, [f.rule for f in out.findings])


def _apply_guard(r: MemoryRecord, g: guard.GuardResult) -> None:
    r.content = g.content
    r.guard = {"flags": g.flags, "scanner_rules": g.rules}
    if g.quarantine_reason:
        r.status = RecordStatus.quarantined.value
        r.quarantine_reason = g.quarantine_reason
    r.trust_score = guard.trust_score(r.source.get("type", ""), Verification(r.verification),
                                      RecordStatus(r.status), g.flags)
    r.embedding = to_list(embed(r.content))
    r.embedding_model = EMBEDDING_MODEL
    r.content_hash = _norm_hash(r.content)


def _audit(db: Session, ctx: AuthContext, action: str, r: MemoryRecord, **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="memory_record", resource_id=r.id,
                 details={"kind": r.kind, "source_type": r.source.get("type"), "size": len(r.content),
                          "content_sha256": r.content_hash, **details})


# ------------------------------------------------------------------ CRUD

def create_record_ex(db: Session, ctx: AuthContext, body: MemoryCreate) -> tuple[MemoryRecordOut, bool]:
    """Returns (record, created). created=False means an identical record of this user already existed (dedup)."""
    _gate(db, ctx, "memory.write")
    stype = body.source.type
    if not _can_manage(ctx):
        if body.verification != Verification.unverified:
            raise Forbidden("Records are created unverified; a memory manager verifies them",
                            details={"source_type": stype})
        if body.shared and guard.is_external(stype):
            raise Forbidden("Sharing content from a non-user source requires memory:manage",
                            details={"source_type": stype})
    if body.verification == Verification.disputed:
        raise ValidationFailed("A new record cannot be created as disputed", details={"field": "verification"})
    expires = _expiry(body.retention, body.ttl_days)
    tags = _norm_tags(body.tags)
    h = _norm_hash(body.content)
    dup = db.execute(select(MemoryRecord).where(
        MemoryRecord.tenant_id == ctx.tenant_id, MemoryRecord.created_by == ctx.user_id,
        MemoryRecord.content_hash == h, MemoryRecord.shared == body.shared)).scalars().first()
    if dup is not None and not _is_expired(dup):
        return to_out(dup), False

    r = MemoryRecord(tenant_id=ctx.tenant_id, created_by=ctx.user_id, content=body.content, content_hash=h,
                     kind=body.kind.value, source=body.source.model_dump(), verification=body.verification.value,
                     status=RecordStatus.active.value, retention=body.retention.value, expires_at=expires,
                     tags=tags, tags_flat=_flat(tags), meta=_clean_meta(body.metadata), shared=body.shared)
    r.id = uuid.uuid4()
    _apply_guard(r, _scan(db, ctx, body.content, str(r.id)))
    db.add(r)
    db.flush()
    _audit(db, ctx, "memory.create", r, status=r.status, trust=r.trust_score)
    if r.status == RecordStatus.quarantined.value:
        _audit(db, ctx, "memory.quarantine", r, reason=r.quarantine_reason)
    return to_out(r), True


def create_record(db: Session, ctx: AuthContext, body: MemoryCreate) -> MemoryRecordOut:
    return create_record_ex(db, ctx, body)[0]


def get_record(db: Session, ctx: AuthContext, record_id: uuid.UUID) -> MemoryRecordOut:
    return to_out(_get(db, ctx, record_id))


def list_records(db: Session, ctx: AuthContext, *, limit: int | None = None, cursor: str | None = None,
                 kind: str | None = None, verification: str | None = None, status: str | None = None,
                 tag: str | None = None, q: str | None = None) -> tuple[list[MemoryRecordOut], str | None]:
    stmt = _visible(select(MemoryRecord), ctx, manage_sees_all=True)
    now = utcnow()
    if kind:
        stmt = stmt.where(MemoryRecord.kind == kind)
    if verification:
        stmt = stmt.where(MemoryRecord.verification == verification)
    if status:
        live = or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now)
        if status == RecordStatus.expired.value:
            stmt = stmt.where(MemoryRecord.expires_at <= now)
        elif status == RecordStatus.active.value:
            stmt = stmt.where(MemoryRecord.status == "active", live)
        elif status == RecordStatus.quarantined.value:
            stmt = stmt.where(MemoryRecord.status == "quarantined")
        else:
            raise ValidationFailed("Invalid status filter", details={"allowed": ["active", "quarantined", "expired"]})
    if tag:
        stmt = stmt.where(MemoryRecord.tags_flat.like(f"%|{_like_escape(tag.strip().lower())}|%", escape="\\"))
    if q:
        stmt = stmt.where(func.lower(MemoryRecord.content).like(f"%{_like_escape(q.lower())}%", escape="\\"))
    rows, nxt = paginate(db, stmt, MemoryRecord, limit=limit, cursor=cursor)
    return [to_out(r) for r in rows], nxt


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def update_record(db: Session, ctx: AuthContext, record_id: uuid.UUID, body: MemoryUpdate) -> MemoryRecordOut:
    r = _get(db, ctx, record_id, write=True)
    _gate(db, ctx, "memory.write", str(r.id))
    fields = body.model_fields_set
    changed: list[str] = []
    if "content" in fields and body.content is not None and _norm_hash(body.content) != r.content_hash:
        db.add(MemoryRecordVersion(tenant_id=r.tenant_id, record_id=r.id, version=r.version, content=r.content,
                                   content_hash=r.content_hash, verification=r.verification, edited_by=ctx.user_id))
        r.version += 1
        # edited content is no longer what was verified; the scan + trust rules run again from scratch
        r.verification = Verification.unverified.value
        _apply_guard(r, _scan(db, ctx, body.content, str(r.id)))
        changed.append("content")
    if "tags" in fields and body.tags is not None:
        r.tags = _norm_tags(body.tags)
        r.tags_flat = _flat(r.tags)
        changed.append("tags")
    if "shared" in fields and body.shared is not None and body.shared != r.shared:
        stype = (r.source or {}).get("type", "")
        if body.shared and guard.is_external(stype) and not _can_manage(ctx):
            raise Forbidden("Sharing content from a non-user source requires memory:manage",
                            details={"source_type": stype})
        r.shared = body.shared
        changed.append("shared")
    if ("retention" in fields and body.retention is not None) or "ttl_days" in fields:
        retention = RetentionPolicy(body.retention or r.retention)
        ttl = body.ttl_days if "ttl_days" in fields and body.ttl_days is not None else _existing_ttl(r)
        r.expires_at = _expiry(retention, ttl)
        r.retention = retention.value
        changed.append("retention")
    db.flush()
    _audit(db, ctx, "memory.update", r, changed=changed, version=r.version, status=r.status)
    if "content" in changed and r.status == RecordStatus.quarantined.value:
        _audit(db, ctx, "memory.quarantine", r, reason=r.quarantine_reason)
    return to_out(r)


def _existing_ttl(r: MemoryRecord) -> int | None:
    if r.retention == RetentionPolicy.ttl.value and r.expires_at is not None:
        return max(1, (r.expires_at - r.created_at).days)
    return None


def _drop_vectors(db: Session, ctx: AuthContext, ids: list[str]) -> None:
    """Hard deletes also remove the derived embedding rows (embeddings_vector has no FK to this table)."""
    from ..embeddings import service as emb  # lazy: embeddings lazily imports memory

    emb.delete_vectors(db, ctx, "memory", ids)


def delete_record(db: Session, ctx: AuthContext, record_id: uuid.UUID) -> None:
    """Hard delete (user deletion): the row, its embedding and its version history are removed."""
    r = _get(db, ctx, record_id, write=True)
    _gate(db, ctx, "memory.write", str(r.id))
    _audit(db, ctx, "memory.delete", r)
    for v in db.execute(select(MemoryRecordVersion).where(MemoryRecordVersion.record_id == r.id,
                                                          MemoryRecordVersion.tenant_id == ctx.tenant_id)).scalars():
        db.delete(v)
    db.delete(r)
    db.flush()
    _drop_vectors(db, ctx, [str(r.id)])


def verify_record(db: Session, ctx: AuthContext, record_id: uuid.UUID, body: VerifyIn) -> MemoryRecordOut:
    r = _get(db, ctx, record_id)
    prev = r.verification
    r.verification = body.verification.value
    r.trust_score = guard.trust_score(r.source.get("type", ""), body.verification, RecordStatus(r.status),
                                      list(r.guard.get("flags", [])))
    if body.note:
        r.meta = {**r.meta, "verification_note": body.note}
    db.flush()
    _audit(db, ctx, "memory.verify", r, previous=prev, verification=r.verification)
    return to_out(r)


def release_record(db: Session, ctx: AuthContext, record_id: uuid.UUID) -> MemoryRecordOut:
    r = _get(db, ctx, record_id)
    if r.status != RecordStatus.quarantined.value:
        raise Conflict("Record is not quarantined")
    _gate(db, ctx, "memory.release", str(r.id))
    r.status = RecordStatus.active.value
    r.quarantine_reason = None
    r.guard = {**r.guard, "released_by": str(ctx.user_id), "released_at": utcnow().isoformat()}
    r.trust_score = guard.trust_score(r.source.get("type", ""), Verification(r.verification), RecordStatus.active,
                                      list(r.guard.get("flags", [])))
    db.flush()
    _audit(db, ctx, "memory.release", r)
    return to_out(r)


def purge_expired(db: Session, ctx: AuthContext) -> int:
    _gate(db, ctx, "memory.purge")
    rows = list(db.execute(select(MemoryRecord).where(MemoryRecord.tenant_id == ctx.tenant_id,
                                                      MemoryRecord.expires_at <= utcnow())).scalars())
    for r in rows:
        for v in db.execute(select(MemoryRecordVersion).where(MemoryRecordVersion.record_id == r.id,
                                                              MemoryRecordVersion.tenant_id == ctx.tenant_id)).scalars():
            db.delete(v)
        db.delete(r)
    db.flush()
    _drop_vectors(db, ctx, [str(r.id) for r in rows])
    audit.record(db, ctx, "memory.purge", resource_type="memory_record", details={"purged": len(rows)})
    return len(rows)


# ------------------------------------------------------------------ retrieval

def search(db: Session, ctx: AuthContext, body: SearchIn) -> list[SearchHitOut]:
    now = utcnow()
    stmt = _visible(select(MemoryRecord), ctx, manage_sees_all=False).where(
        MemoryRecord.status == RecordStatus.active.value,
        or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now))
    if body.kinds:
        stmt = stmt.where(MemoryRecord.kind.in_([k.value for k in body.kinds]))
    cands = list(db.execute(stmt.order_by(MemoryRecord.created_at.desc()).limit(MAX_CANDIDATES)).scalars())
    if body.min_verification is not None:
        need = _VER_RANK[body.min_verification]
        cands = [r for r in cands if _VER_RANK[Verification(r.verification)] >= need]
    if body.tags:
        want = set(_norm_tags(body.tags))
        cands = [r for r in cands if want & set(r.tags)]
    if not cands:
        return []
    vectors = np.array([r.embedding if r.embedding_model == EMBEDDING_MODEL and r.embedding else
                        to_list(embed(r.content)) for r in cands], dtype=np.float32)
    ranked = retrieval.rank(body.query, [r.content for r in cands], vectors, mode=body.mode, k=body.k)
    return [SearchHitOut(record=to_out(cands[s.index]), score=round(s.score, 4), keyword_score=round(s.keyword, 4),
                         semantic_score=round(s.semantic, 4)) for s in ranked]


def retrieve_for_prompt(db: Session, ctx: AuthContext, query: str, k: int = 5) -> list[str]:
    """Top-k records as strings already delimited as untrusted data, labelled with verification. Disputed excluded."""
    hits = search(db, ctx, SearchIn(query=query[:2000] or " ", k=max(1, min(k, 50))))
    out: list[str] = []
    for h in hits:
        if h.record.verification == Verification.disputed:
            continue
        out.append(security.wrap_untrusted(h.record.content, f"memory_{h.record.kind.value}_{h.record.verification.value}"))
    return out


# ------------------------------------------------------------------ stats / overview

def stats(db: Session, ctx: AuthContext) -> MemoryStats:
    base = _visible(select(MemoryRecord), ctx, manage_sees_all=True).subquery()
    now = utcnow()

    def grouped(col: Any) -> dict[str, int]:
        return {str(k): int(n) for k, n in db.execute(select(col, func.count()).select_from(base).group_by(col))}

    total = db.execute(select(func.count()).select_from(base)).scalar_one()
    quarantined = db.execute(select(func.count()).select_from(base).where(base.c.status == "quarantined")).scalar_one()
    expired = db.execute(select(func.count()).select_from(base).where(base.c.expires_at <= now)).scalar_one()
    return MemoryStats(total=total, by_kind=grouped(base.c.kind), by_verification=grouped(base.c.verification),
                       quarantined=quarantined, expired_pending_purge=expired)


def overview_section(db: Session, ctx: AuthContext) -> dict[str, Any]:
    s = stats(db, ctx)
    return {"records": s.total, "unverified": s.by_verification.get("unverified", 0), "quarantined": s.quarantined}
