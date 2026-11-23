"""Innovation lifecycle service. Gates read real stored artifacts and real sandbox results; generated code only runs
through the `sandbox` registry service; approval writes a release RECORD and deploys nothing."""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.innovation import (
    STAGE_ORDER,
    AdvanceIn,
    ArtifactCreate,
    ArtifactKind,
    ArtifactOut,
    IdeaCreate,
    IdeaOut,
    IdeaStage,
    PrototypeRunIn,
    ReleaseRecordOut,
    ReviewDecisionIn,
)
from ..contracts.object_storage import Namespace
from ..contracts.protocols import SERVICE_OBJECT_STORE, SERVICE_SANDBOX
from ..contracts.sandbox import SandboxRequest, SandboxRunOut, SandboxRunStatus
from ..errors import Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from ..security import service as security
from .models import InnovationArtifact, InnovationIdea, InnovationRelease, InnovationRun

RELEASE_ACTION = "innovation.release"
INLINE_LIMIT = 64_000  # larger artifacts go to the object store when it is available
TERMINAL = frozenset({IdeaStage.approved_release, IdeaStage.rejected, IdeaStage.archived})
FROZEN = TERMINAL | {IdeaStage.human_review}  # artifacts are bound by the release approval: no changes from here
GATES: dict[IdeaStage, str] = {
    IdeaStage.feasibility: "none",
    IdeaStage.research: "at least one note artifact (feasibility assessment)",
    IdeaStage.design: "at least one report artifact (research findings)",
    IdeaStage.prototype: "at least one design artifact",
    IdeaStage.testing: "a code artifact and a tests artifact",
    IdeaStage.evaluation: "the latest sandbox run executed the tests and all passed",
    IdeaStage.human_review: "an evaluation record and passing tests from the latest sandbox run",
}
_NEXT = dict(zip(STAGE_ORDER, STAGE_ORDER[1:], strict=False))


def release_resource(idea_id: uuid.UUID) -> str:
    return f"innovation_idea:{idea_id}"


def release_context(idea_id: uuid.UUID, hashes: dict[str, str]) -> dict[str, Any]:
    return {"idea_id": str(idea_id), "artifact_hashes": hashes}


def _audit(db: Session, ctx: AuthContext, action: str, i: InnovationIdea, **details: Any) -> None:
    audit.record(db, ctx, action, resource_type="innovation_idea", resource_id=i.id,
                 details={"stage": i.stage, "title": i.title[:80], **details})


def _hist(i: InnovationIdea, ctx: AuthContext, event: str, **extra: Any) -> None:
    i.history = [*i.history, {"at": utcnow().isoformat(), "by": str(ctx.user_id), "stage": i.stage, "event": event, **extra}]


# ------------------------------------------------------------------ reads
def get_idea(db: Session, ctx: AuthContext, iid: uuid.UUID) -> InnovationIdea:
    i = db.execute(select(InnovationIdea).where(InnovationIdea.id == iid,
                                                InnovationIdea.tenant_id == ctx.tenant_id)).scalars().first()
    if i is None:
        raise NotFound("Idea not found")
    return i


def _artifacts(db: Session, ctx: AuthContext, iid: uuid.UUID) -> list[InnovationArtifact]:
    return list(db.execute(select(InnovationArtifact).where(
        InnovationArtifact.idea_id == iid, InnovationArtifact.tenant_id == ctx.tenant_id
    ).order_by(InnovationArtifact.created_at, InnovationArtifact.id)).scalars())


def idea_out(db: Session, i: InnovationIdea) -> IdeaOut:
    n = db.execute(select(func.count()).select_from(InnovationArtifact).where(
        InnovationArtifact.idea_id == i.id, InnovationArtifact.tenant_id == i.tenant_id)).scalar_one()
    runs = db.execute(select(InnovationRun.id).where(
        InnovationRun.idea_id == i.id, InnovationRun.tenant_id == i.tenant_id
    ).order_by(InnovationRun.created_at, InnovationRun.id)).scalars().all()
    return IdeaOut(id=i.id, title=i.title, description=i.description, domain=i.domain, stage=IdeaStage(i.stage),
                   generated_by_agent=i.generated_by_agent, artifact_count=n, sandbox_run_ids=list(runs),
                   last_test_passed=i.last_test_passed, evaluation=i.evaluation, reviewed_by=i.reviewed_by,
                   release_record_id=i.release_record_id, created_by=i.created_by, created_at=i.created_at,
                   updated_at=i.updated_at)


def list_ideas(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, stage: str | None,
               q: str | None) -> tuple[list[InnovationIdea], str | None]:
    stmt = select(InnovationIdea).where(InnovationIdea.tenant_id == ctx.tenant_id)
    if stage:
        if stage not in {s.value for s in IdeaStage}:
            raise ValidationFailed("Unknown stage filter", details={"field": "stage"})
        stmt = stmt.where(InnovationIdea.stage == stage)
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(InnovationIdea.title.ilike(like, escape="\\")
                          | InnovationIdea.description.ilike(like, escape="\\"))
    return paginate(db, stmt, InnovationIdea, limit=limit, cursor=cursor)


# ------------------------------------------------------------------ mutations
def create_idea(db: Session, ctx: AuthContext, body: IdeaCreate) -> IdeaOut:
    security.require_allowed(db, ctx, "innovation.idea.create")
    i = InnovationIdea(tenant_id=ctx.tenant_id, title=body.title, description=body.description, domain=body.domain,
                       stage=IdeaStage.idea.value, generated_by_agent=body.generated_by_agent, history=[],
                       created_by=ctx.user_id)
    _hist(i, ctx, "created")
    db.add(i)
    db.flush()
    _audit(db, ctx, "innovation.idea.create", i, generated_by_agent=i.generated_by_agent)
    return idea_out(db, i)


def _store_content(db: Session, ctx: AuthContext, name: str, raw: bytes) -> uuid.UUID | None:
    store = registry.get_service(SERVICE_OBJECT_STORE)
    if len(raw) <= INLINE_LIMIT or store is None:
        return None
    return store.put(db, ctx.tenant_id, Namespace.artifacts, name, raw, content_type="text/plain",
                     created_by=ctx.user_id).id


def add_artifact(db: Session, ctx: AuthContext, iid: uuid.UUID, body: ArtifactCreate) -> ArtifactOut:
    i = get_idea(db, ctx, iid)
    if IdeaStage(i.stage) in FROZEN:
        raise Conflict(f"Artifacts cannot be added at stage '{i.stage}' (they are bound by the human review)")
    security.require_allowed(db, ctx, "innovation.artifact.create", f"innovation_idea:{i.id}")
    raw = body.content.encode("utf-8")
    obj_id = _store_content(db, ctx, body.name, raw)
    a = InnovationArtifact(tenant_id=ctx.tenant_id, idea_id=i.id, kind=body.kind.value, name=body.name,
                           language=body.language, content=None if obj_id else body.content, size=len(raw),
                           sha256=hashlib.sha256(raw).hexdigest(), object_id=obj_id, created_by=ctx.user_id)
    db.add(a)
    if body.kind in (ArtifactKind.code, ArtifactKind.tests) and i.last_test_passed is not None:
        i.last_test_passed = None  # a previous run no longer describes the current artifacts
        _hist(i, ctx, "test result invalidated by new code/tests artifact")
    db.flush()
    _audit(db, ctx, "innovation.artifact.create", i, artifact_id=str(a.id), kind=a.kind, sha256=a.sha256, size=a.size)
    return art_out(a)


def art_out(a: InnovationArtifact) -> ArtifactOut:
    return ArtifactOut(id=a.id, idea_id=a.idea_id, kind=ArtifactKind(a.kind), name=a.name, language=a.language,
                       size=a.size, sha256=a.sha256, object_id=a.object_id, created_by=a.created_by,
                       created_at=a.created_at)


def list_artifacts(db: Session, ctx: AuthContext, iid: uuid.UUID) -> list[ArtifactOut]:
    get_idea(db, ctx, iid)
    return [art_out(a) for a in _artifacts(db, ctx, iid)]


def _get_artifact(db: Session, ctx: AuthContext, aid: uuid.UUID) -> InnovationArtifact:
    a = db.execute(select(InnovationArtifact).where(InnovationArtifact.id == aid,
                                                    InnovationArtifact.tenant_id == ctx.tenant_id)).scalars().first()
    if a is None:
        raise NotFound("Artifact not found")
    return a


def _text(db: Session, ctx: AuthContext, a: InnovationArtifact) -> str:
    if a.object_id is None:
        return a.content or ""
    store = registry.get_service(SERVICE_OBJECT_STORE)
    if store is None:
        raise Unavailable("Object storage is not available; artifact content cannot be read", code="unavailable")
    raw: bytes = store.get(db, ctx.tenant_id, a.object_id)
    if hashlib.sha256(raw).hexdigest() != a.sha256:
        raise Conflict("Artifact content failed its checksum")
    return raw.decode("utf-8", "replace")


def artifact_content(db: Session, ctx: AuthContext, aid: uuid.UUID) -> str:
    return _text(db, ctx, _get_artifact(db, ctx, aid))


def _check_gate(db: Session, ctx: AuthContext, i: InnovationIdea, to: IdeaStage) -> None:
    kinds = {a.kind for a in _artifacts(db, ctx, i.id)}
    ok = True
    if to == IdeaStage.research:
        ok = ArtifactKind.note.value in kinds
    elif to == IdeaStage.design:
        ok = ArtifactKind.report.value in kinds
    elif to == IdeaStage.prototype:
        ok = ArtifactKind.design.value in kinds
    elif to == IdeaStage.testing:
        ok = {ArtifactKind.code.value, ArtifactKind.tests.value} <= kinds
    elif to == IdeaStage.evaluation:
        ok = i.last_test_passed is True
    elif to == IdeaStage.human_review:
        ok = i.last_test_passed is True and i.evaluation is not None
    if not ok:
        raise Conflict(f"Gate not met for '{to.value}': {GATES[to]}")


def _latest_run(db: Session, ctx: AuthContext, iid: uuid.UUID) -> InnovationRun | None:
    return db.execute(select(InnovationRun).where(
        InnovationRun.idea_id == iid, InnovationRun.tenant_id == ctx.tenant_id
    ).order_by(InnovationRun.created_at.desc(), InnovationRun.id.desc()).limit(1)).scalars().first()


def advance(db: Session, ctx: AuthContext, iid: uuid.UUID, body: AdvanceIn) -> IdeaOut:
    i = get_idea(db, ctx, iid)
    cur, to = IdeaStage(i.stage), body.to_stage
    if cur in TERMINAL:
        raise Conflict(f"Idea is '{cur.value}' and cannot change stage")
    if to == IdeaStage.approved_release or (cur == IdeaStage.human_review and to != IdeaStage.archived):
        raise Conflict("Release approval and review outcomes are only reachable through the human review endpoint")
    if to == IdeaStage.rejected:
        raise Conflict("Rejection is a human review decision")
    security.require_allowed(db, ctx, "innovation.idea.advance", f"innovation_idea:{i.id}")
    if to != IdeaStage.archived:
        if _NEXT.get(cur) != to:
            raise Conflict(f"Stages cannot be skipped or reversed: '{cur.value}' -> '{to.value}'")
        if to == IdeaStage.evaluation:
            _check_gate(db, ctx, i, to)
            run = _latest_run(db, ctx, i.id)
            tests = (run.result or {}).get("tests") if run else None
            i.evaluation = {"supplied": body.evaluation,  # recorded verbatim, authored by the caller
                            "derived": {"sandbox_run_id": str(run.id) if run else None,
                                        "code_sha256": run.code_sha256 if run else None, "tests": tests},
                            "recorded_by": str(ctx.user_id), "recorded_at": utcnow().isoformat()}
        else:
            _check_gate(db, ctx, i, to)
    i.stage = to.value
    _hist(i, ctx, "advance", notes=body.notes[:500])
    db.flush()
    _audit(db, ctx, "innovation.idea.advance", i, to=to.value)
    return idea_out(db, i)


def prototype_run(db: Session, ctx: AuthContext, iid: uuid.UUID, body: PrototypeRunIn) -> SandboxRunOut:
    i = get_idea(db, ctx, iid)
    if IdeaStage(i.stage) not in (IdeaStage.prototype, IdeaStage.testing):
        raise Conflict(f"Prototype runs are only allowed at stages prototype/testing, not '{i.stage}'")
    code = _get_artifact(db, ctx, body.code_artifact_id)
    tests = _get_artifact(db, ctx, body.tests_artifact_id) if body.tests_artifact_id else None
    if code.idea_id != i.id or code.kind != ArtifactKind.code.value:
        raise ValidationFailed("code_artifact_id must be a code artifact of this idea")
    if tests is not None and (tests.idea_id != i.id or tests.kind != ArtifactKind.tests.value):
        raise ValidationFailed("tests_artifact_id must be a tests artifact of this idea")
    sb = registry.get_service(SERVICE_SANDBOX)
    if sb is None:
        raise Unavailable("Sandbox module is not available; the code was NOT executed", code="unavailable")
    code_text = _text(db, ctx, code)
    tests_text = _text(db, ctx, tests) if tests else None
    req = SandboxRequest(language=code.language or "python", code=code_text, tests=tests_text,
                         isolation=body.isolation, purpose="innovation")  # type: ignore[arg-type]
    res = sb.run(db, ctx, req, approval_id=body.approval_id)
    summary = res.tests
    clean = bool(summary and summary.total > 0 and summary.failed == 0 and summary.errors == 0)
    if res.status == SandboxRunStatus.succeeded and clean:
        passed: bool | None = True
    elif res.status in (SandboxRunStatus.failed, SandboxRunStatus.timeout) or (summary and not clean and summary.total):
        passed = False
    else:
        passed = None  # no tests executed, refused, or infrastructure error: no pass/fail claim
    rec = InnovationRun(tenant_id=ctx.tenant_id, idea_id=i.id, code_artifact_id=code.id,
                        tests_artifact_id=tests.id if tests else None, status=res.status.value, tests_passed=passed,
                        code_sha256=code.sha256, result=res.model_dump(mode="json"), created_by=ctx.user_id,
                        finished_at=utcnow())
    db.add(rec)
    db.flush()
    i.last_test_passed = passed
    _hist(i, ctx, "prototype run", sandbox_run=str(rec.id), status=rec.status, tests_passed=passed)
    db.flush()
    _audit(db, ctx, "innovation.prototype.run", i, sandbox_run=str(rec.id), status=rec.status,
           code_sha256=code.sha256, tests_passed=passed)
    data = res.model_dump()
    data.update(id=rec.id, purpose="innovation", code_sha256=code.sha256, created_by=ctx.user_id,
                created_at=rec.created_at, finished_at=rec.finished_at)
    return SandboxRunOut(**data)


def _hashes(db: Session, ctx: AuthContext, iid: uuid.UUID) -> dict[str, str]:
    out: dict[str, str] = {}
    for a in _artifacts(db, ctx, iid):
        key = f"{a.kind}/{a.name}"
        if key in out:
            key = f"{key}#{str(a.id)[:8]}"
        out[key] = a.sha256
    return out


def review(db: Session, ctx: AuthContext, iid: uuid.UUID, body: ReviewDecisionIn) -> IdeaOut:
    i = get_idea(db, ctx, iid)
    if IdeaStage(i.stage) != IdeaStage.human_review:
        raise Conflict(f"Review decisions require stage human_review, not '{i.stage}'")
    if ctx.user_id == i.created_by:
        raise Forbidden("Reviewer must differ from the idea's creator", code="forbidden")
    if body.decision == "reject":
        i.stage, i.reviewed_by = IdeaStage.rejected.value, ctx.user_id
        _hist(i, ctx, "review rejected", note=body.note[:500])
        db.flush()
        _audit(db, ctx, "innovation.review.reject", i, note=body.note[:200])
        return idea_out(db, i)
    if i.last_test_passed is not True or i.evaluation is None:
        raise Conflict("Cannot approve: the latest sandbox run did not pass its tests or no evaluation is recorded")
    hashes = _hashes(db, ctx, i.id)
    res, wctx = release_resource(i.id), release_context(i.id, hashes)
    if body.approval_id is not None:
        security.consume_approval(db, ctx, body.approval_id, RELEASE_ACTION, resource=res, context=wctx)
        approval_id: uuid.UUID | None = body.approval_id
    else:
        approval_id = security.require_allowed(db, ctx, RELEASE_ACTION, res, wctx).approval_id
    if approval_id is None:
        raise Conflict("Release needs a human-decided security approval bound to this exact idea and artifacts")
    a = security.get_approval(db, ctx, approval_id)
    if a.decided_by is None or a.decided_by == i.created_by or a.decided_by == ctx.user_id:
        raise Forbidden("The bound approval must be decided by a human other than the creator and the requester",
                        code="forbidden")
    rec = InnovationRelease(tenant_id=ctx.tenant_id, idea_id=i.id, approved_by=ctx.user_id, approval_id=approval_id,
                            note=body.note, artifact_hashes=hashes)
    db.add(rec)
    db.flush()
    i.stage, i.reviewed_by, i.release_record_id = IdeaStage.approved_release.value, ctx.user_id, rec.id
    _hist(i, ctx, "review approved (release record only; nothing deployed)", release_record=str(rec.id))
    db.flush()
    _audit(db, ctx, "innovation.release", i, release_record_id=str(rec.id), approval_id=str(approval_id),
           decided_by=str(a.decided_by), deploys_nothing=True)
    return idea_out(db, i)


def release_record(db: Session, ctx: AuthContext, iid: uuid.UUID) -> ReleaseRecordOut:
    i = get_idea(db, ctx, iid)
    r = db.execute(select(InnovationRelease).where(InnovationRelease.id == i.release_record_id,
                                                   InnovationRelease.tenant_id == ctx.tenant_id)
                   ).scalars().first() if i.release_record_id else None
    if r is None:
        raise NotFound("No release record: the idea has not been approved")
    return ReleaseRecordOut(id=r.id, idea_id=r.idea_id, approved_by=r.approved_by, note=r.note,
                            artifact_hashes=r.artifact_hashes, deploys_nothing=True, created_at=r.created_at)
