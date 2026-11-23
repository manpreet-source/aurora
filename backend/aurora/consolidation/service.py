"""Consolidation service: runs, review queues, decisions, versions. Records are only ever changed through
`aurora.memory.service` (audited, policy-gated); this module never writes memory tables directly except the
embedding/hash refresh of the explicit `consolidate` step and merge provenance on the kept record."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import numpy as np
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.consolidation import (
    ConsolidationKind,
    ContradictionOut,
    ContradictionResolveIn,
    DuplicateDecisionIn,
    DuplicateGroupOut,
    PoisonDecisionIn,
    PoisonReviewItemOut,
    RecordVersionOut,
    RunCreate,
    RunOut,
    RunState,
)
from ..contracts.memory import EMBEDDING_MODEL, Verification, VerifyIn
from ..contracts.protocols import SERVICE_EMBEDDINGS
from ..contracts.tasks import TaskCreate
from ..errors import ApprovalRequired, Conflict, Forbidden, NotFound, ValidationFailed
from ..memory import service as mem
from ..pagination import paginate
from ..security import service as security
from ..tasks import service as tasks_service
from . import detect
from .models import (
    ConsolidationContradiction,
    ConsolidationDuplicateGroup,
    ConsolidationMergeLink,
    ConsolidationPoisonItem,
    ConsolidationRecordEvent,
    ConsolidationRun,
)

log = logging.getLogger("aurora.consolidation")
MemoryRecord = mem.MemoryRecord
MemoryRecordVersion = mem.MemoryRecordVersion
MAX_SCAN = 5000  # newest active records considered per run (reported as `truncated` when exceeded)
MAX_BUCKET = 1500  # per visibility bucket (pairwise matrix); newest first
STALE_DAYS = 180
PREVIEW = 20
LIMITS_NOTE = ("duplicates: exact hash + embedding cosine; contradictions: lexical negation/numeric/antonym rules "
               "(heuristic, not semantic proof)")
_VER_RANK = {"disputed": 0, "unverified": 1, "user_verified": 2, "source_verified": 2}


def _can_manage_memory(ctx: AuthContext) -> bool:
    return ctx.can("memory:manage")


def _need_memory_manage(ctx: AuthContext) -> None:
    if not _can_manage_memory(ctx):
        raise Forbidden("This change modifies memory records and requires memory:manage",
                        details={"required": ["memory:manage"]}, code="permission_denied")


def _gate(db: Session, ctx: AuthContext, action: str, resource: str | None = None) -> None:
    security.require_allowed(db, ctx, action, resource)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _key(ids: list[str]) -> str:
    return _sha("|".join(sorted(ids)))


def _flat(tags: list[str]) -> str:
    return "|" + "|".join(tags) + "|" if tags else ""


def _vis(stmt: Select[Any], model: Any, ctx: AuthContext) -> Select[Any]:
    stmt = stmt.where(model.tenant_id == ctx.tenant_id)
    if _can_manage_memory(ctx):
        return stmt
    return stmt.where(or_(model.shared.is_(True), model.owner_id == ctx.user_id))


# ------------------------------------------------------------------ outputs

def run_out(r: ConsolidationRun) -> RunOut:
    return RunOut(id=r.id, kind=ConsolidationKind(r.kind), state=RunState(r.state), dry_run=r.dry_run, task_id=r.task_id,
                  summary=dict(r.summary), error=r.error, created_by=r.created_by, created_at=r.created_at,
                  finished_at=r.finished_at)


def dup_out(g: ConsolidationDuplicateGroup) -> DuplicateGroupOut:
    return DuplicateGroupOut(id=g.id, record_ids=[uuid.UUID(x) for x in g.record_ids], similarity=g.similarity,
                             method=g.method, status=g.status, created_at=g.created_at)


def contra_out(c: ConsolidationContradiction) -> ContradictionOut:
    return ContradictionOut(id=c.id, record_a=c.record_a, record_b=c.record_b, reason=c.reason,
                            evidence=list(c.evidence), status=c.status, resolution=c.resolution, created_at=c.created_at)


def poison_out(p: ConsolidationPoisonItem) -> PoisonReviewItemOut:
    return PoisonReviewItemOut(id=p.id, record_id=p.record_id, reasons=list(p.reasons), status=p.status,
                               created_at=p.created_at)


# ------------------------------------------------------------------ runs

def start_run(db: Session, ctx: AuthContext, body: RunCreate, engine: Any) -> RunOut:
    _gate(db, ctx, "consolidation.run")
    if not body.dry_run:
        _need_memory_manage(ctx)
    run = ConsolidationRun(tenant_id=ctx.tenant_id, kind=body.kind.value, state=RunState.queued.value,
                           dry_run=body.dry_run, similarity_threshold=body.similarity_threshold, summary={},
                           created_by=ctx.user_id)
    db.add(run)
    db.flush()
    audit.record(db, ctx, "consolidation.run", resource_type="consolidation_run", resource_id=run.id,
                 details={"kind": body.kind.value, "dry_run": body.dry_run, "threshold": body.similarity_threshold})
    task = tasks_service.submit(db, ctx, TaskCreate(
        kind="consolidation.run", title=f"Memory consolidation ({body.kind.value}{', dry run' if body.dry_run else ''})",
        input={"run_id": str(run.id), "kind": body.kind.value, "dry_run": body.dry_run,
               "similarity_threshold": body.similarity_threshold}), engine)
    run.task_id = task.id
    db.flush()
    return run_out(run)


def list_runs(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, kind: str | None,
              state: str | None) -> tuple[list[RunOut], str | None]:
    stmt = select(ConsolidationRun).where(ConsolidationRun.tenant_id == ctx.tenant_id)
    if kind:
        stmt = stmt.where(ConsolidationRun.kind == kind)
    if state:
        stmt = stmt.where(ConsolidationRun.state == state)
    rows, nxt = paginate(db, stmt, ConsolidationRun, limit=limit, cursor=cursor)
    return [run_out(r) for r in rows], nxt


def get_run(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> RunOut:
    r = db.execute(select(ConsolidationRun).where(ConsolidationRun.id == run_id,
                                                  ConsolidationRun.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Consolidation run not found")
    return run_out(r)


# ------------------------------------------------------------------ analysis helpers

def _vectors(db: Session, ctx: AuthContext, recs: list[Any]) -> tuple[np.ndarray, str, bool]:
    """(matrix, model name, neural). Uses the `embeddings` service when registered and working, else stored/local vectors."""
    svc = registry.get_service(SERVICE_EMBEDDINGS)
    if svc is not None and recs:
        try:
            rows: list[list[float]] = []
            meta: dict[str, Any] = {}
            texts = [r.content for r in recs]
            for i in range(0, len(texts), 64):
                vecs, meta = svc.embed(db, ctx, texts[i:i + 64])
                rows.extend(vecs)
            if len(rows) == len(recs):
                return (np.array(rows, dtype=np.float64), str(meta.get("model", "unknown")), bool(meta.get("neural", False)))
        except Exception as exc:  # noqa: BLE001  (service failure degrades to the local seam)
            log.warning("embeddings service failed, using local vectors: %s", type(exc).__name__)
    mat = np.array([r.embedding if r.embedding_model == EMBEDDING_MODEL and r.embedding else mem.to_list(mem.embed(r.content))
                    for r in recs], dtype=np.float64) if recs else np.zeros((0, 0))
    return mat, EMBEDDING_MODEL, False


def _active(db: Session, tenant_id: uuid.UUID) -> tuple[list[Any], int]:
    now = utcnow()
    stmt = select(MemoryRecord).where(MemoryRecord.tenant_id == tenant_id, MemoryRecord.status == "active",
                                      or_(MemoryRecord.expires_at.is_(None), MemoryRecord.expires_at > now))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = list(db.execute(stmt.order_by(MemoryRecord.created_at.desc(), MemoryRecord.id.desc()).limit(MAX_SCAN)).scalars())
    return rows, max(0, total - len(rows))


def _buckets(recs: list[Any]) -> dict[tuple[str | None, bool], list[Any]]:
    """Records are only compared with records the same audience can see: shared<->shared, private<->same creator."""
    out: dict[tuple[str | None, bool], list[Any]] = {}
    for r in recs:
        key = (None, True) if r.shared else (str(r.created_by), False)
        out.setdefault(key, []).append(r)
    return out


def _cands(recs: list[Any]) -> list[detect.Cand]:
    return [detect.Cand(id=str(r.id), content=r.content, content_hash=r.content_hash, trust=r.trust_score) for r in recs]


# ------------------------------------------------------------------ the run

def execute_run(db: Session, ctx: AuthContext, run: ConsolidationRun, check: Callable[[], None],
                progress: Callable[[float, str], None] | None = None) -> dict[str, Any]:
    """Compute everything the kind asks for. dry_run: nothing is persisted but a preview in the summary."""
    kind = ConsolidationKind(run.kind)
    dry = run.dry_run
    if not dry:
        _need_memory_manage(ctx)
    todo = ([k for k in ConsolidationKind if k not in (ConsolidationKind.all,)] if kind == ConsolidationKind.all else [kind])
    recs, truncated = _active(db, run.tenant_id)
    summary: dict[str, Any] = {"scanned": len(recs), "truncated": truncated, "dry_run": dry, "limits": LIMITS_NOTE,
                               "duplicate_groups": 0, "contradictions": 0, "expired": 0, "flagged": 0}
    preview: dict[str, list[Any]] = {}
    vec_cache: dict[str, tuple[np.ndarray, str, bool]] = {}

    def bucket_vectors(bkey: str, rows: list[Any]) -> tuple[np.ndarray, str, bool]:
        if bkey not in vec_cache:
            vec_cache[bkey] = _vectors(db, ctx, rows)
        return vec_cache[bkey]

    for n, step in enumerate(todo):
        check()
        if progress:
            progress(n / max(1, len(todo)), step.value)
        if step == ConsolidationKind.consolidate:
            _step_consolidate(db, recs, dry, summary)
        elif step in (ConsolidationKind.dedupe, ConsolidationKind.contradictions):
            for bk, rows in _buckets(recs).items():
                check()
                rows = rows[:MAX_BUCKET]
                if len(rows) < 2:
                    continue
                mat, model, neural = bucket_vectors(str(bk), rows)
                summary["embedding_model"], summary["neural_embeddings"] = model, neural
                if step == ConsolidationKind.dedupe:
                    _step_dedupe(db, run, rows, mat, model, bk, dry, summary, preview)
                else:
                    _step_contradictions(db, run, rows, mat, bk, dry, summary, preview)
        elif step == ConsolidationKind.freshness:
            _step_freshness(db, ctx, run, dry, summary)
        elif step == ConsolidationKind.poison_review:
            _step_poison(db, run, dry, summary)
    if dry and preview:
        summary["preview"] = preview
    if progress:
        progress(1.0, "done")
    return summary


def _step_consolidate(db: Session, recs: list[Any], dry: bool, summary: dict[str, Any]) -> None:
    stale = [r for r in recs if r.embedding_model != EMBEDDING_MODEL or not r.embedding]
    drift = [r for r in recs if r.content_hash != mem._norm_hash(r.content)]
    summary["stale_embeddings"], summary["hash_drift"] = len(stale), len(drift)
    if dry:
        return
    for r in stale:
        r.embedding, r.embedding_model = mem.to_list(mem.embed(r.content)), EMBEDDING_MODEL
    for r in drift:
        r.content_hash = mem._norm_hash(r.content)
    db.flush()
    summary["embeddings_refreshed"], summary["hashes_repaired"] = len(stale), len(drift)


def _step_dedupe(db: Session, run: ConsolidationRun, rows: list[Any], mat: np.ndarray, model: str,
                 bk: tuple[str | None, bool], dry: bool, summary: dict[str, Any], preview: dict[str, list[Any]]) -> None:
    found = detect.find_duplicates(_cands(rows), mat, run.similarity_threshold)
    summary["duplicate_groups"] += len(found)
    for ids, sim, method in found:
        if dry:
            if len(preview.setdefault("duplicates", [])) < PREVIEW:
                preview["duplicates"].append({"record_ids": ids, "similarity": sim, "method": method})
            continue
        key = _key(ids)
        if db.execute(select(ConsolidationDuplicateGroup.id).where(
                ConsolidationDuplicateGroup.tenant_id == run.tenant_id,
                ConsolidationDuplicateGroup.group_key == key)).first():
            continue
        db.add(ConsolidationDuplicateGroup(
            tenant_id=run.tenant_id, group_key=key, record_ids=ids, similarity=sim,
            method="hash-exact" if method == "hash-exact" else f"embedding-cosine ({model})", status="open",
            owner_id=None if bk[1] else uuid.UUID(str(bk[0])), shared=bk[1], run_id=run.id))
        summary["duplicates_new"] = summary.get("duplicates_new", 0) + 1
    db.flush()


def _step_contradictions(db: Session, run: ConsolidationRun, rows: list[Any], mat: np.ndarray,
                         bk: tuple[str | None, bool], dry: bool, summary: dict[str, Any],
                         preview: dict[str, list[Any]]) -> None:
    by_id = {str(r.id): r for r in rows}
    found = detect.find_contradictions(_cands(rows), mat)
    summary["contradictions"] += len(found)
    for a, b, reason in found:
        if dry:
            if len(preview.setdefault("contradictions", [])) < PREVIEW:
                preview["contradictions"].append({"record_a": a, "record_b": b, "reason": reason})
            continue
        key = _key([a, b])
        if db.execute(select(ConsolidationContradiction.id).where(
                ConsolidationContradiction.tenant_id == run.tenant_id,
                ConsolidationContradiction.pair_key == key)).first():
            continue
        db.add(ConsolidationContradiction(
            tenant_id=run.tenant_id, pair_key=key, record_a=uuid.UUID(a), record_b=uuid.UUID(b), reason=reason,
            evidence=[{"record_id": a, "excerpt": detect.excerpt(by_id[a].content)},
                      {"record_id": b, "excerpt": detect.excerpt(by_id[b].content)}],
            status="open", owner_id=None if bk[1] else uuid.UUID(str(bk[0])), shared=bk[1], run_id=run.id))
        summary["contradictions_new"] = summary.get("contradictions_new", 0) + 1
    db.flush()


def _step_freshness(db: Session, ctx: AuthContext, run: ConsolidationRun, dry: bool, summary: dict[str, Any]) -> None:
    now = utcnow()
    expired = db.execute(select(func.count()).select_from(MemoryRecord).where(
        MemoryRecord.tenant_id == run.tenant_id, MemoryRecord.expires_at <= now)).scalar_one()
    cutoff = now - timedelta(days=STALE_DAYS)
    stale = db.execute(select(func.count()).select_from(MemoryRecord).where(
        MemoryRecord.tenant_id == run.tenant_id, MemoryRecord.status == "active", MemoryRecord.retention == "keep",
        MemoryRecord.verification == "unverified", MemoryRecord.updated_at < cutoff)).scalar_one()
    summary["expired"], summary["stale_unverified"], summary["stale_after_days"] = int(expired), int(stale), STALE_DAYS
    if not dry and expired:
        try:
            summary["expired_purged"] = mem.purge_expired(db, ctx)
        except ApprovalRequired as exc:  # bulk deletion is approval-bound (memory.purge); nothing was deleted
            summary["expired_purged"] = 0
            summary["purge_blocked"] = {"reason": "approval_required", "approval_id": (exc.details or {}).get("approval_id")}


def _step_poison(db: Session, run: ConsolidationRun, dry: bool, summary: dict[str, Any]) -> None:
    recs = list(db.execute(select(MemoryRecord).where(MemoryRecord.tenant_id == run.tenant_id)
                           .order_by(MemoryRecord.created_at.desc()).limit(MAX_SCAN)).scalars())
    flagged = 0
    for r in recs:
        g = r.guard or {}
        reasons: list[str] = []
        if r.status == "quarantined":
            reasons.append(f"quarantined: {r.quarantine_reason or 'unspecified'}")
        reasons += [f"guard flag: {f}" for f in g.get("flags", [])]
        reasons += [f"scanner rule: {x}" for x in g.get("scanner_rules", [])]
        if not reasons:
            continue
        sha = _sha(r.content)
        prior = db.execute(select(ConsolidationPoisonItem).where(
            ConsolidationPoisonItem.tenant_id == run.tenant_id, ConsolidationPoisonItem.record_id == r.id,
            ConsolidationPoisonItem.content_sha256 == sha)).scalars().first()
        if prior is not None:
            if prior.status == "pending":
                flagged += 1
            continue
        flagged += 1
        if not dry:
            db.add(ConsolidationPoisonItem(tenant_id=run.tenant_id, record_id=r.id, content_sha256=sha, reasons=reasons,
                                           status="pending", run_id=run.id))
    summary["flagged"] = flagged
    db.flush()


# ------------------------------------------------------------------ queues

def list_duplicates(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                    status: str | None) -> tuple[list[DuplicateGroupOut], str | None]:
    stmt = _vis(select(ConsolidationDuplicateGroup), ConsolidationDuplicateGroup, ctx)
    if status:
        stmt = stmt.where(ConsolidationDuplicateGroup.status == status)
    rows, nxt = paginate(db, stmt, ConsolidationDuplicateGroup, limit=limit, cursor=cursor)
    return [dup_out(g) for g in rows], nxt


def list_contradictions(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                        status: str | None) -> tuple[list[ContradictionOut], str | None]:
    stmt = _vis(select(ConsolidationContradiction), ConsolidationContradiction, ctx)
    if status:
        stmt = stmt.where(ConsolidationContradiction.status == status)
    rows, nxt = paginate(db, stmt, ConsolidationContradiction, limit=limit, cursor=cursor)
    return [contra_out(c) for c in rows], nxt


def list_poison(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None,
                status: str | None) -> tuple[list[PoisonReviewItemOut], str | None]:
    stmt = select(ConsolidationPoisonItem).where(ConsolidationPoisonItem.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(ConsolidationPoisonItem.status == status)
    rows, nxt = paginate(db, stmt, ConsolidationPoisonItem, limit=limit, cursor=cursor)
    return [poison_out(p) for p in rows], nxt


def _get_owned(db: Session, ctx: AuthContext, model: Any, id_: uuid.UUID, what: str) -> Any:
    row = db.execute(_vis(select(model).where(model.id == id_), model, ctx)).scalar_one_or_none()
    if row is None:
        raise NotFound(f"{what} not found")
    return row


def _event(db: Session, r: Any, change: str, actor: uuid.UUID | None) -> None:
    db.add(ConsolidationRecordEvent(tenant_id=r.tenant_id, record_id=r.id, version=r.version,
                                    content_sha256=_sha(r.content), change=change, actor_id=actor))


def _close_for_removed(db: Session, tenant_id: uuid.UUID, ids: list[uuid.UUID], why: str, actor: uuid.UUID) -> None:
    for c in db.execute(select(ConsolidationContradiction).where(
            ConsolidationContradiction.tenant_id == tenant_id, ConsolidationContradiction.status == "open",
            or_(ConsolidationContradiction.record_a.in_(ids), ConsolidationContradiction.record_b.in_(ids)))).scalars():
        c.status, c.resolution, c.decided_by = "dismissed", why, actor
    for p in db.execute(select(ConsolidationPoisonItem).where(
            ConsolidationPoisonItem.tenant_id == tenant_id, ConsolidationPoisonItem.status == "pending",
            ConsolidationPoisonItem.record_id.in_(ids))).scalars():
        p.status, p.note, p.decided_by = "purged", why, actor


def decide_duplicate(db: Session, ctx: AuthContext, group_id: uuid.UUID, body: DuplicateDecisionIn) -> DuplicateGroupOut:
    g = _get_owned(db, ctx, ConsolidationDuplicateGroup, group_id, "Duplicate group")
    _gate(db, ctx, "consolidation.duplicate.decide", str(g.id))
    if g.status != "open":
        raise Conflict("Duplicate group already decided", details={"status": g.status})
    if body.action == "dismiss":
        g.status, g.decided_by = "dismissed", ctx.user_id
        audit.record(db, ctx, "consolidation.duplicate.decide", resource_type="duplicate_group", resource_id=g.id,
                     details={"action": "dismiss", "records": len(g.record_ids)})
        return dup_out(g)
    _need_memory_manage(ctx)
    ids = [uuid.UUID(x) for x in g.record_ids]
    recs = {r.id: r for r in db.execute(select(MemoryRecord).where(MemoryRecord.tenant_id == ctx.tenant_id,
                                                                    MemoryRecord.id.in_(ids))).scalars()}
    if len(recs) < 2:
        raise Conflict("Fewer than two members still exist; dismiss this group")
    if body.keep_record_id is not None:
        if body.keep_record_id not in recs:
            raise ValidationFailed("keep_record_id is not a member of this group", details={"field": "keep_record_id"})
        keeper = recs[body.keep_record_id]
    else:
        keeper = sorted(recs.values(), key=lambda r: (-_VER_RANK.get(r.verification, 1), -r.trust_score, r.created_at, str(r.id)))[0]
    losers = [r for r in recs.values() if r.id != keeper.id]
    provenance = list(keeper.meta.get("merged_from", []))
    tags = list(keeper.tags)
    now = utcnow().isoformat()
    for lo in losers:
        entry = {"record_id": str(lo.id), "content_sha256": lo.content_hash, "created_by": str(lo.created_by),
                 "source": lo.source, "created_at": lo.created_at.isoformat(), "merged_at": now}
        provenance.append(entry)
        db.add(ConsolidationMergeLink(tenant_id=ctx.tenant_id, keeper_id=keeper.id, merged_record_id=lo.id,
                                      merged_sha256=lo.content_hash, merged_source=dict(lo.source),
                                      merged_created_by=lo.created_by, group_id=g.id, decided_by=ctx.user_id))
        tags += [t for t in lo.tags if t not in tags]
    keeper.meta = {**keeper.meta, "merged_from": provenance}
    keeper.tags, keeper.tags_flat = tags, _flat(tags)
    _event(db, keeper, "merged", ctx.user_id)
    removed = [lo.id for lo in losers]
    for lo in losers:
        mem.delete_record(db, ctx, lo.id)
    _close_for_removed(db, ctx.tenant_id, removed, f"record merged into {keeper.id}", ctx.user_id)
    g.status, g.keep_record_id, g.decided_by = "merged", keeper.id, ctx.user_id
    db.flush()
    audit.record(db, ctx, "consolidation.duplicate.decide", resource_type="duplicate_group", resource_id=g.id,
                 details={"action": "merge", "kept": str(keeper.id), "merged": [str(x) for x in removed]})
    return dup_out(g)


def resolve_contradiction(db: Session, ctx: AuthContext, cid: uuid.UUID, body: ContradictionResolveIn) -> ContradictionOut:
    c = _get_owned(db, ctx, ConsolidationContradiction, cid, "Contradiction")
    _gate(db, ctx, "consolidation.contradiction.resolve", str(c.id))
    if c.status != "open":
        raise Conflict("Contradiction already decided", details={"status": c.status})
    disputed: uuid.UUID | None = None
    if body.keep_record_id is not None:
        if body.status != "resolved":
            raise ValidationFailed("keep_record_id is only valid with status=resolved", details={"field": "keep_record_id"})
        if body.keep_record_id not in (c.record_a, c.record_b):
            raise ValidationFailed("keep_record_id must be one of the two records", details={"field": "keep_record_id"})
        _need_memory_manage(ctx)
        disputed = c.record_b if body.keep_record_id == c.record_a else c.record_a
        other = db.execute(select(MemoryRecord).where(MemoryRecord.id == disputed,
                                                      MemoryRecord.tenant_id == ctx.tenant_id)).scalar_one_or_none()
        if other is not None:
            mem.verify_record(db, ctx, disputed, VerifyIn(verification=Verification.disputed,
                                                          note=f"contradiction {c.id}: {body.resolution}"[:500]))
            _event(db, other, "verification_changed", ctx.user_id)
    c.status, c.resolution, c.decided_by = body.status, body.resolution, ctx.user_id
    db.flush()
    audit.record(db, ctx, "consolidation.contradiction.resolve", resource_type="contradiction", resource_id=c.id,
                 details={"status": body.status, "kept": str(body.keep_record_id) if body.keep_record_id else None,
                          "disputed": str(disputed) if disputed else None})
    return contra_out(c)


def decide_poison(db: Session, ctx: AuthContext, item_id: uuid.UUID, body: PoisonDecisionIn) -> PoisonReviewItemOut:
    p = db.execute(select(ConsolidationPoisonItem).where(ConsolidationPoisonItem.id == item_id,
                                                         ConsolidationPoisonItem.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Poison review item not found")
    _need_memory_manage(ctx)
    _gate(db, ctx, "consolidation.poison.decide", str(p.id))
    if p.status != "pending":
        raise Conflict("Review item already decided", details={"status": p.status})
    rec = db.execute(select(MemoryRecord).where(MemoryRecord.id == p.record_id,
                                                MemoryRecord.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if rec is None:
        p.status, p.note, p.decided_by = "purged", "record no longer exists", ctx.user_id
        db.flush()
        return poison_out(p)
    if _sha(rec.content) != p.content_sha256:
        raise Conflict("Record content changed since it was queued; run a new poison_review scan",
                       details={"record_id": str(rec.id)})
    if body.action == "release":
        if rec.status == "quarantined":
            mem.release_record(db, ctx, rec.id)
        p.status = "released"
    else:
        _gate(db, ctx, "consolidation.purge", str(rec.id))  # approval-bound: raises 409 approval_required first
        mem.delete_record(db, ctx, rec.id)
        p.status = "purged"
    p.note, p.decided_by = body.note, ctx.user_id
    db.flush()
    audit.record(db, ctx, "consolidation.poison.decide", resource_type="poison_review", resource_id=p.id,
                 details={"action": body.action, "record_id": str(p.record_id), "reasons": len(p.reasons)})
    return poison_out(p)


# ------------------------------------------------------------------ versions

def record_versions(db: Session, ctx: AuthContext, record_id: uuid.UUID) -> list[RecordVersionOut]:
    cur = mem.get_record(db, ctx, record_id)  # visibility + tenant check (NotFound otherwise)
    row = db.execute(select(MemoryRecord).where(MemoryRecord.id == record_id,
                                                MemoryRecord.tenant_id == ctx.tenant_id)).scalar_one()
    out: list[RecordVersionOut] = []
    for v in db.execute(select(MemoryRecordVersion).where(MemoryRecordVersion.record_id == record_id,
                                                          MemoryRecordVersion.tenant_id == ctx.tenant_id)).scalars():
        out.append(RecordVersionOut(record_id=record_id, version=v.version, content_sha256=_sha(v.content),
                                    change="created" if v.version == 1 else "edited", created_at=v.created_at))
    out.append(RecordVersionOut(record_id=record_id, version=row.version, content_sha256=_sha(row.content),
                                change="created" if row.version == 1 else "edited", created_at=cur.updated_at))
    for e in db.execute(select(ConsolidationRecordEvent).where(ConsolidationRecordEvent.record_id == record_id,
                                                               ConsolidationRecordEvent.tenant_id == ctx.tenant_id)).scalars():
        out.append(RecordVersionOut(record_id=record_id, version=e.version, content_sha256=_sha(row.content),
                                    change=e.change, created_at=e.created_at))
    out.sort(key=lambda v: (v.version, v.change not in ("created", "edited"), v.created_at))
    return out


# ------------------------------------------------------------------ overview

def counts(db: Session, ctx: AuthContext) -> dict[str, int]:
    d = db.execute(_vis(select(func.count()).select_from(ConsolidationDuplicateGroup), ConsolidationDuplicateGroup, ctx)
                   .where(ConsolidationDuplicateGroup.status == "open")).scalar_one()
    c = db.execute(_vis(select(func.count()).select_from(ConsolidationContradiction), ConsolidationContradiction, ctx)
                   .where(ConsolidationContradiction.status == "open")).scalar_one()
    return {"duplicates_open": int(d), "contradictions_open": int(c)}
