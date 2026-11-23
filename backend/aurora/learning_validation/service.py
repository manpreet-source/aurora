"""Knowledge validation pipeline. All rule-based; weights live in the module constants and the tenant policy.

Order: (1) injection/secret scan (content is untrusted data), (2) licence gate, (3) exact-duplicate gate,
(4) scoring (source, licence, reliability, freshness; weights `WEIGHTS`), (5) conflict linking against stored memory,
(6) decision, (7) retention, (8) store accepted knowledge as an UNVERIFIED memory record (never source_verified).
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections import Counter
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.collab import ReviewKind
from ..contracts.common import AuthContext
from ..contracts.learning_validation import (
    CandidateIn,
    CandidateOut,
    CandidateStatus,
    DatasetItem,
    LeakageIn,
    LeakageReport,
    RetentionStatus,
    ScoreBreakdown,
    SplitIn,
    SplitOut,
    ValidationPolicyIn,
    ValidationPolicyOut,
    ValidationStatsOut,
)
from ..contracts.memory import MemoryCreate, RecordKind, SearchIn, SourceRef
from ..contracts.security import ScanVerdict
from ..errors import AppError, NotFound, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from . import leakage
from .models import LvCandidate, LvPolicy

PURGED = "[content purged: retention expired or candidate rejected; only the sha256 is kept]"
WEIGHTS = {"source": 0.25, "licence": 0.25, "reliability": 0.30, "freshness": 0.20}
DEFAULT_RELIABILITY = 0.5  # used when the submitter gives none: "unknown", neither good nor bad (documented)
UNKNOWN_LICENCE_SCORE = 0.3
NO_DATE_FRESHNESS = 0.5
DEFAULT_POLICY: dict[str, Any] = {
    "licence_allowlist": ["cc0-1.0", "cc-by-4.0", "cc-by-sa-4.0", "mit", "apache-2.0", "bsd-3-clause", "public-domain",
                          "owned", "internal"],
    "allow_unknown_licence": False,
    "min_total_score": 0.6,
    "review_band": 0.1,
    "source_weights": {"paper": 0.9, "document": 0.7, "upload": 0.6, "user": 0.6, "url": 0.5, "tool": 0.5, "model": 0.3},
    "freshness_half_life_days": 730,
    "retention_days_by_source": {"paper": None, "document": None, "user": None, "upload": 365, "url": 180,
                                 "tool": 90, "model": 30},
}
REVIEW_BY_FRACTION = 0.5  # status switches to `review_by` for time-limited sources
_NEG = re.compile(r"\b(not|no|never|cannot|can't|isn't|aren't|doesn't|don't|false|without|neither)\b", re.I)
_NUM = re.compile(r"\d+(?:\.\d+)?")
_TOK = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "is", "are", "to", "in", "and", "it", "that", "this", "for", "on", "be", "was", "as"}
_MEM_SOURCE: dict[str, Literal["user", "upload", "conversation", "url", "tool", "model"]] = {"url": "url", "paper": "url", "document": "upload", "upload": "upload", "tool": "tool", "model": "model",
               "user": "user"}


# ------------------------------------------------------------------ policy
def _policy_row(db: Session, ctx: AuthContext) -> LvPolicy | None:
    return db.execute(select(LvPolicy).where(LvPolicy.tenant_id == ctx.tenant_id)).scalars().first()


def _policy(db: Session, ctx: AuthContext) -> dict[str, Any]:
    row = _policy_row(db, ctx)
    return {**DEFAULT_POLICY, **(row.data if row else {})}


def get_policy(db: Session, ctx: AuthContext) -> ValidationPolicyOut:
    return ValidationPolicyOut(**_policy(db, ctx))


def update_policy(db: Session, ctx: AuthContext, body: ValidationPolicyIn) -> ValidationPolicyOut:
    changes = body.model_dump(exclude_none=True)
    if "licence_allowlist" in changes:
        changes["licence_allowlist"] = sorted({s.strip().lower() for s in changes["licence_allowlist"] if s.strip()})
    row = _policy_row(db, ctx)
    if row is None:
        row = LvPolicy(tenant_id=ctx.tenant_id, data={}, updated_by=ctx.user_id)
        db.add(row)
    row.data = {**row.data, **changes}
    row.updated_by = ctx.user_id
    db.flush()
    audit.record(db, ctx, "learning.validation.policy.update", resource_type="learning_validation_policy",
                 resource_id=row.id, details={"fields": sorted(changes)})
    return get_policy(db, ctx)


# ------------------------------------------------------------------ scoring
def _freshness(body: CandidateIn, half_life: int) -> float:
    if body.published_date is None:
        return NO_DATE_FRESHNESS
    age = max(0.0, (utcnow() - body.published_date).total_seconds() / 86400)
    return round(0.5 ** (age / half_life), 4)


def _tokens(text: str) -> set[str]:
    return {t for t in _TOK.findall(text.lower()) if t not in _STOP}


def _conflicts(a: str, b: str) -> bool:
    """Heuristic (documented limit): same subject (token Jaccard >= 0.5) but opposite negation or different numbers."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb or len(ta & tb) / len(ta | tb) < 0.5:
        return False
    if bool(_NEG.search(a)) != bool(_NEG.search(b)):
        return True
    na, nb = set(_NUM.findall(a)), set(_NUM.findall(b))
    return bool(na and nb and na != nb)


def find_conflicts(db: Session, ctx: AuthContext, content: str) -> list[uuid.UUID]:
    from ..memory import service as memory

    try:
        hits = memory.search(db, ctx, SearchIn(query=content[:2000], k=10))
    except AppError:
        return []
    return [h.record.id for h in hits if _conflicts(content, h.record.content)]


# ------------------------------------------------------------------ provenance
SELF_ASSERTED_LICENCES = frozenset({"owned", "internal"})  # anyone can claim these; need a reviewer unless privileged
UNRESOLVED_SOURCE_WEIGHT = 0.3  # = model weight: an unresolved claim of provenance earns no source credit


def resolve_source(db: Session, ctx: AuthContext, source_type: str, ref: str | None) -> bool:
    """True only when source_ref resolves to a STORED record of this tenant (paper / document / upload)."""
    r = (ref or "").strip()
    if not r:
        return False
    try:
        uid: uuid.UUID | None = uuid.UUID(r.removeprefix("paper:").removeprefix("document:").removeprefix("upload:"))
    except ValueError:
        uid = None
    if source_type == "paper":
        from ..research_lab.models import ResearchPaper as P
        conds = [P.doi == r.removeprefix("doi:").lower(), P.doi == r, P.url == r, P.external_id == r]
        if uid is not None:
            conds.append(P.id == uid)
        return db.execute(select(P.id).where(P.tenant_id == ctx.tenant_id, or_(*conds)).limit(1)).first() is not None
    if uid is None:
        return False
    if source_type == "document":
        from ..documents.models import DocumentsDocument as D
        return db.execute(select(D.id).where(D.id == uid, D.tenant_id == ctx.tenant_id)).first() is not None
    if source_type == "upload":
        from ..uploads.models import Upload as U
        return db.execute(select(U.id).where(U.id == uid, U.tenant_id == ctx.tenant_id)).first() is not None
    return False


# ------------------------------------------------------------------ pipeline
def _retention(policy: dict[str, Any], source: str, status: CandidateStatus) -> tuple[RetentionStatus, Any]:
    now = utcnow()
    if status in (CandidateStatus.rejected, CandidateStatus.superseded):
        return RetentionStatus.expire, now
    days = policy["retention_days_by_source"].get(source)
    if days is None:
        return RetentionStatus.keep, None
    return RetentionStatus.review_by, now + timedelta(days=int(days * REVIEW_BY_FRACTION))


def out(r: LvCandidate) -> CandidateOut:
    return CandidateOut(id=r.id, status=CandidateStatus(r.status), reasons=list(r.reasons),
                        scores=ScoreBreakdown(**r.scores), retention=RetentionStatus(r.retention),
                        retention_until=r.retention_until, conflicts_with=[uuid.UUID(str(x)) for x in r.conflicts_with],
                        memory_record_id=r.memory_record_id, scan_verdict=r.scan_verdict, source_type=r.source_type,
                        source_ref=r.source_ref, license=r.license, content_sha256=r.content_sha256,
                        created_by=r.created_by, created_at=r.created_at)


def validate(db: Session, ctx: AuthContext, body: CandidateIn) -> CandidateOut:
    from ..collab import service as collab
    from ..memory import service as memory

    pol = _policy(db, ctx)
    sha = hashlib.sha256(leakage.normalise(body.content).encode()).hexdigest()
    reasons: list[tuple[str, str]] = []  # (code, text): hard rejections
    review: list[tuple[str, str]] = []

    scan = security.scan_text(db, ctx, body.content, "learning_validation", sha[:16])
    verdict = scan.verdict or ScanVerdict.clean
    if verdict == ScanVerdict.blocked:
        reasons.append(("scan_blocked", "Content matched prompt-injection/secret rules and was blocked"))
    elif verdict == ScanVerdict.suspicious:
        review.append(("scan_suspicious", "Content looks suspicious to the injection scanner; human review required"))

    lic = (body.license or "").strip().lower() or None
    allow = {s.lower() for s in pol["licence_allowlist"]}
    if lic is None:
        lic_score = UNKNOWN_LICENCE_SCORE
        if not pol["allow_unknown_licence"]:
            reasons.append(("licence_unknown", "Licence is unknown and the policy does not allow unknown licences"))
    elif lic in allow:
        lic_score = 1.0
    else:
        lic_score = 0.0
        reasons.append(("licence_not_allowed", f"Licence '{lic}' is not on the policy allowlist"))

    dup = db.execute(select(LvCandidate.id).where(
        LvCandidate.tenant_id == ctx.tenant_id, LvCandidate.content_sha256 == sha,
        LvCandidate.status == CandidateStatus.accepted.value)).first()
    if dup is not None:
        reasons.append(("duplicate", f"Identical content was already accepted (candidate {dup[0]})"))

    src_score = float(pol["source_weights"].get(body.source_type, 0.3))
    resolved = body.source_type in ("model", "user", "tool") or resolve_source(db, ctx, body.source_type, body.source_ref)
    if not resolved:  # self-asserted provenance: no source credit, and a human must look at it
        src_score = min(src_score, UNRESOLVED_SOURCE_WEIGHT)
        review.append(("source_unresolved", f"source_ref does not resolve to a stored {body.source_type}; "
                                            "provenance is self-asserted and unverified"))
    if lic in SELF_ASSERTED_LICENCES and not ctx.can("learning:manage"):
        review.append(("licence_self_asserted", f"Licence '{lic}' is self-asserted; reviewer confirmation required"))
    rel = DEFAULT_RELIABILITY if body.reliability is None else body.reliability
    fresh = _freshness(body, int(pol["freshness_half_life_days"]))
    total = round(WEIGHTS["source"] * src_score + WEIGHTS["licence"] * lic_score + WEIGHTS["reliability"] * rel
                  + WEIGHTS["freshness"] * fresh, 4)
    scores = ScoreBreakdown(source=src_score, licence=lic_score, reliability=rel, freshness=fresh, total=total)
    mn, band = float(pol["min_total_score"]), float(pol["review_band"])
    if total < mn:
        text = f"Total score {total:.3f} is below the minimum {mn:.3f}"
        if total >= mn - band and not reasons:
            review.append(("score_borderline", text + " but within the review band"))
        else:
            reasons.append(("score_low", text))

    conflicts: list[uuid.UUID] = [] if reasons else find_conflicts(db, ctx, body.content)
    if conflicts:
        review.append(("conflict", f"Content conflicts with {len(conflicts)} stored memory record(s)"))

    if reasons:
        status, items = CandidateStatus.rejected, reasons
    elif review:
        status, items = CandidateStatus.needs_review, review
    else:
        status, items = CandidateStatus.accepted, []
    retention, until = _retention(pol, body.source_type, status)
    row = LvCandidate(tenant_id=ctx.tenant_id, status=status.value, reasons=[t for _, t in items],
                      reason_codes=[c for c, _ in items], scores=scores.model_dump(), total_score=total,
                      retention=retention.value, retention_until=until, conflicts_with=[str(c) for c in conflicts],
                      scan_verdict=verdict.value, source_type=body.source_type, source_ref=body.source_ref,
                      license=lic, topic=body.topic, content_sha256=sha, created_by=ctx.user_id,
                      # never persist raw secrets; rejected/blocked content is not kept at all (hash only)
                      content=PURGED if status == CandidateStatus.rejected else security.scanners.redact_secrets(body.content))
    row.id = uuid.uuid4()
    db.add(row)
    db.flush()

    if status == CandidateStatus.accepted:
        rec = memory.create_record(db, ctx, MemoryCreate(
            content=body.content, kind=RecordKind.fact,
            source=SourceRef(type=_MEM_SOURCE[body.source_type], ref=body.source_ref,
                             note=f"learning_validation candidate {row.id} ({body.source_type}, licence {lic})"),
            tags=["learning-validated"] + ([body.topic[:40]] if body.topic else []),
            metadata={"validation_candidate_id": str(row.id), "validation_score": total, "license": lic,
                      "source_ref": body.source_ref, "source_type": body.source_type, "source_resolved": resolved}, shared=False))
        row.memory_record_id = rec.id
        if rec.status.value == "quarantined":  # memory's poisoning guard has the last word
            row.status = CandidateStatus.needs_review.value
            row.reasons = ["Memory poisoning guard quarantined the stored record; human review required"]
            row.reason_codes = ["memory_quarantined"]
            status = CandidateStatus.needs_review
    if status == CandidateStatus.needs_review:
        collab.enqueue_review(db, ctx, kind=ReviewKind.knowledge_candidate, title=f"Knowledge candidate ({body.source_type})",
                              summary="; ".join(row.reasons), ref_module="learning_validation", ref_id=str(row.id),
                              evidence=[{"candidate_id": str(row.id), "total_score": total,
                                         "conflicts_with": [str(c) for c in conflicts]}])
    db.flush()
    audit.record(db, ctx, "learning.validation.candidate", resource_type="learning_validation_candidate",
                 resource_id=row.id, details={"status": row.status, "reason_codes": row.reason_codes, "total": total,
                                              "source_type": body.source_type, "content_sha256": sha})
    return out(row)


def list_candidates(db: Session, ctx: AuthContext, *, limit: int, cursor: str | None,
                    status: str | None) -> tuple[list[LvCandidate], str | None]:
    stmt = select(LvCandidate).where(LvCandidate.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(LvCandidate.status == status)
    return paginate(db, stmt, LvCandidate, limit=limit, cursor=cursor)


def get_candidate(db: Session, ctx: AuthContext, cid: uuid.UUID) -> LvCandidate:
    r = db.get(LvCandidate, cid)
    if r is None or r.tenant_id != ctx.tenant_id:
        raise NotFound("Candidate not found")
    return r


def stats(db: Session, ctx: AuthContext) -> ValidationStatsOut:
    rows = db.execute(select(LvCandidate.status, func.count()).where(LvCandidate.tenant_id == ctx.tenant_id)
                      .group_by(LvCandidate.status)).all()
    by = {s.value: 0 for s in CandidateStatus}
    by.update({k: int(v) for k, v in rows})
    codes: Counter[str] = Counter()
    for (cs,) in db.execute(select(LvCandidate.reason_codes).where(
            LvCandidate.tenant_id == ctx.tenant_id, LvCandidate.status == CandidateStatus.rejected.value)):
        codes.update(cs)
    return ValidationStatsOut(total=sum(by.values()), by_status=by,
                              top_reject_reasons=[{"reason": c, "count": n} for c, n in codes.most_common(10)])


# ------------------------------------------------------------------ leakage / split
def _unique(items: list[DatasetItem]) -> None:
    ids = [i.id for i in items]
    dups = [i for i, n in Counter(ids).items() if n > 1]
    if dups:
        raise ValidationFailed("Item ids must be unique", details={"duplicate_ids": dups[:10]})


def leakage_check(db: Session, ctx: AuthContext, body: LeakageIn) -> LeakageReport:
    _unique(body.items)
    rep = leakage.check(body.items, body.eval_reference_ids, body.near_dup_threshold)
    audit.record(db, ctx, "learning.validation.leakage_check", resource_type="dataset",
                 details={"items": len(body.items), "ok": rep.ok, "findings": len(rep.findings)})
    return rep


def make_split(db: Session, ctx: AuthContext, body: SplitIn) -> SplitOut:
    _unique(body.items)
    if any(r < 0 for r in body.ratios) or not math.isclose(sum(body.ratios), 1.0, abs_tol=1e-6):
        raise ValidationFailed("ratios must be non-negative and sum to 1", details={"ratios": list(body.ratios)})
    if body.group_key is not None and body.group_key not in leakage.GROUP_KEYS:
        raise ValidationFailed("group_key must be one of " + ", ".join(leakage.GROUP_KEYS),
                               details={"group_key": body.group_key})
    res = leakage.split(body.items, body.ratios, body.seed, body.group_key)
    audit.record(db, ctx, "learning.validation.split", resource_type="dataset",
                 details={"items": len(body.items), "seed": body.seed, "leakage_ok": res.leakage.ok,
                          "sizes": [len(res.train), len(res.validation), len(res.test)]})
    return res


# ------------------------------------------------------------------ retention
def purge_expired(db: Session, tenant_id: uuid.UUID, now: Any = None) -> dict[str, int]:
    """Enforce retention: candidates with retention=expire whose retention_until has passed lose their content
    (the sha256 and the decision stay for audit). review_by items are only counted (a human decides)."""
    now = now or utcnow()
    purged = 0
    for r in db.execute(select(LvCandidate).where(
            LvCandidate.tenant_id == tenant_id, LvCandidate.retention == RetentionStatus.expire.value,
            LvCandidate.retention_until.is_not(None), LvCandidate.retention_until <= now,
            LvCandidate.content != PURGED)).scalars():
        r.content = PURGED
        purged += 1
    overdue = db.execute(select(func.count()).select_from(LvCandidate).where(
        LvCandidate.tenant_id == tenant_id, LvCandidate.retention == RetentionStatus.review_by.value,
        LvCandidate.retention_until.is_not(None), LvCandidate.retention_until <= now)).scalar_one()
    db.flush()
    return {"purged": purged, "review_overdue": int(overdue)}


# ------------------------------------------------------------------ human review outcome
def on_review_resolved(db: Session, ctx: AuthContext, ref_id: str, outcome: str, note: str | None) -> None:
    """Called by collab (resolver plugin 'review_resolver') in the same transaction when a knowledge_candidate review is
    resolved. accepted: store the knowledge as an UNVERIFIED, unshared memory record; rejected: close the candidate."""
    from ..memory import service as memory

    try:
        cid = uuid.UUID(ref_id)
    except ValueError:
        return
    row = db.get(LvCandidate, cid)
    if row is None or row.tenant_id != ctx.tenant_id or row.status != CandidateStatus.needs_review.value:
        return
    if outcome == "rejected":
        row.status, row.retention, row.retention_until = (CandidateStatus.rejected.value, RetentionStatus.expire.value,
                                                          utcnow())
        row.content = PURGED
        row.reasons = [*row.reasons, f"Rejected by human review{': ' + note[:200] if note else ''}"]
    elif outcome == "accepted":
        if row.memory_record_id is not None:  # already stored but quarantined by the guard: a memory manager decides
            _audit_review(db, ctx, row, "accepted_record_stays_quarantined")
            return
        if row.content == PURGED:
            raise ValidationFailed("Candidate content is no longer stored; cannot accept")
        rec = memory.create_record(db, ctx, MemoryCreate(
            content=row.content, kind=RecordKind.fact,
            source=SourceRef(type=_MEM_SOURCE[row.source_type], ref=row.source_ref,
                             note=f"learning_validation candidate {row.id} accepted by human review"),
            tags=["learning-validated", "human-reviewed"] + ([row.topic[:40]] if row.topic else []),
            metadata={"validation_candidate_id": str(row.id), "validation_score": row.total_score,
                      "license": row.license, "source_type": row.source_type}, shared=False))
        row.memory_record_id, row.status = rec.id, CandidateStatus.accepted.value
        row.reasons = [*row.reasons, "Accepted by human review (stored unverified)"]
    else:
        return
    db.flush()
    _audit_review(db, ctx, row, outcome)


def _audit_review(db: Session, ctx: AuthContext, row: LvCandidate, outcome: str) -> None:
    audit.record(db, ctx, "learning.validation.review_resolved", resource_type="learning_validation_candidate",
                 resource_id=row.id, details={"outcome": outcome, "status": row.status,
                                              "memory_record_id": str(row.memory_record_id) if row.memory_record_id else None})
