"""research_lab business logic. All reads/writes are tenant-scoped; mutations are audited in the caller's transaction."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from typing import Any

from fastapi import Request
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..clock import utcnow
from ..contracts.common import AuthContext
from ..contracts.research_lab import (
    CitationCreate,
    CompareIn,
    ComparisonOut,
    ComparisonRow,
    HypothesisCreate,
    HypothesisOrigin,
    HypothesisStatusIn,
    NoteCreate,
    PaperCreate,
    PaperImportIn,
    ProjectCreate,
    ProjectUpdate,
    SearchAndAddIn,
    SearchPreviewOut,
    VerificationStatus,
)
from ..contracts.research_sources import SourceRecord, SourceStatus
from ..errors import Conflict, Forbidden, NotFound, Unavailable, ValidationFailed
from ..pagination import paginate
from . import seams
from .models import ResearchCitation, ResearchHypothesis, ResearchNote, ResearchPaper, ResearchProject

# evidence kinds that can support `verified`. `simulation` is deliberately absent: a simulation is a model, not reality.
NON_PAPER_EVIDENCE = frozenset({"experiment", "review"})
VERIFY_PERMISSION = "collab:review"  # existing reviewer permission; a dedicated research:verify needs a contract change
_STOP = frozenset(["this", "that", "with", "from", "have", "were", "been", "their", "which", "these", "those", "than", "then", "into", "over", "under", "about", "also", "such", "using", "used", "more", "most", "other", "some", "only", "when", "where", "while", "what", "will", "would", "could", "should", "there", "they", "them", "each", "both", "between", "within", "without", "based", "paper", "study", "results", "show", "shows"])


# ---- helpers ---------------------------------------------------------------------------------------------------------
def get_project(db: Session, ctx: AuthContext, pid: uuid.UUID) -> ResearchProject:
    p = db.execute(select(ResearchProject).where(ResearchProject.id == pid,
                                                 ResearchProject.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if p is None:
        raise NotFound("Research project not found")
    return p


def _paper(db: Session, ctx: AuthContext, paper_id: uuid.UUID, project_id: uuid.UUID | None = None) -> ResearchPaper:
    q = select(ResearchPaper).where(ResearchPaper.id == paper_id, ResearchPaper.tenant_id == ctx.tenant_id)
    if project_id is not None:
        q = q.where(ResearchPaper.project_id == project_id)
    p = db.execute(q).scalar_one_or_none()
    if p is None:
        raise NotFound("Paper not found in this project")
    return p


def _count(db: Session, model: Any, tenant: uuid.UUID, pid: uuid.UUID) -> int:
    return db.execute(select(func.count()).select_from(model).where(model.project_id == pid,
                                                                    model.tenant_id == tenant)).scalar_one()


def project_out(db: Session, ctx: AuthContext, p: ResearchProject) -> dict[str, Any]:
    d = {c: getattr(p, c) for c in ("id", "title", "objective", "domain", "methodology", "status", "tags",
                                    "created_by", "created_at", "updated_at")}
    d["paper_count"] = _count(db, ResearchPaper, ctx.tenant_id, p.id)
    d["hypothesis_count"] = _count(db, ResearchHypothesis, ctx.tenant_id, p.id)
    d["note_count"] = _count(db, ResearchNote, ctx.tenant_id, p.id)
    return d


def paper_out(p: ResearchPaper) -> dict[str, Any]:
    d = {c: getattr(p, c) for c in ("id", "project_id", "title", "authors", "abstract", "published_date", "doi", "url",
                                    "venue", "license", "source", "external_id", "attribution", "retrieved_at",
                                    "added_by", "created_at")}
    d["verification"] = VerificationStatus.published  # a paper's claims are published, never verified by AURORA
    return d


# ---- projects --------------------------------------------------------------------------------------------------------
def list_projects(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
                  q: str | None) -> tuple[list[ResearchProject], str | None]:
    stmt = select(ResearchProject).where(ResearchProject.tenant_id == ctx.tenant_id)
    if status:
        stmt = stmt.where(ResearchProject.status == status)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(ResearchProject.title).like(like), func.lower(ResearchProject.objective).like(like)))
    return paginate(db, stmt, ResearchProject, limit=limit, cursor=cursor)


def create_project(db: Session, ctx: AuthContext, body: ProjectCreate) -> ResearchProject:
    p = ResearchProject(title=body.title, objective=body.objective, domain=body.domain, methodology=body.methodology,
                        tags=list(body.tags), status="active", created_by=ctx.user_id, tenant_id=ctx.tenant_id)
    db.add(p)
    db.flush()
    audit.record(db, ctx, "research.project.create", resource_type="research_project", resource_id=p.id,
                 details={"title": p.title[:120]})
    return p


def update_project(db: Session, ctx: AuthContext, pid: uuid.UUID, body: ProjectUpdate) -> ResearchProject:
    p = get_project(db, ctx, pid)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is None and k in ("title", "objective", "domain", "methodology", "status", "tags"):
            continue
        setattr(p, k, v.value if hasattr(v, "value") else v)
    db.flush()
    audit.record(db, ctx, "research.project.update", resource_type="research_project", resource_id=p.id,
                 details={"fields": sorted(changes)})
    return p


# ---- papers ----------------------------------------------------------------------------------------------------------
def list_papers(db: Session, ctx: AuthContext, pid: uuid.UUID, *, limit: int | None,
                cursor: str | None) -> tuple[list[ResearchPaper], str | None]:
    get_project(db, ctx, pid)
    stmt = select(ResearchPaper).where(ResearchPaper.project_id == pid, ResearchPaper.tenant_id == ctx.tenant_id)
    return paginate(db, stmt, ResearchPaper, limit=limit, cursor=cursor)


def _scan_verdict(db: Session, ctx: AuthContext, text: str, source: str) -> str:
    """Scan untrusted paper text (verdict recorded in the audit trail; text is stored as data, never as instructions)."""
    if not text:
        return "clean"
    try:
        from ..security import service as sec
        return str(sec.scan_text(db, ctx, text, source=source).verdict.value)
    except Exception:  # noqa: BLE001 - security module unavailable: say so, do not claim clean
        return "unscanned"


def add_paper(db: Session, ctx: AuthContext, pid: uuid.UUID, body: PaperCreate) -> ResearchPaper:
    get_project(db, ctx, pid)
    # A manual entry is never a source-fetched record: source/external_id/licence claims are NOT stored as such
    # (they would pass as fetched metadata and collide with real imports). They are kept only as a visible claim.
    claimed = [f"{k}={v}" for k, v in (("source", body.source.value if body.source else None),
                                       ("external_id", body.external_id), ("license", body.license)) if v]
    attribution = "manual entry (not fetched from a source; provenance unverified)"
    if claimed:
        attribution += "; user-claimed, unverified: " + ", ".join(claimed)
    p = ResearchPaper(project_id=pid, title=body.title, authors=list(body.authors), abstract=body.abstract,
                      published_date=body.published_date, doi=body.doi, url=body.url, venue=body.venue,
                      license=None, source=None, external_id=None, attribution=attribution[:2000],
                      retrieved_at=None, added_by=ctx.user_id, tenant_id=ctx.tenant_id)
    db.add(p)
    db.flush()
    audit.record(db, ctx, "research.paper.add", resource_type="research_paper", resource_id=p.id,
                 details={"project_id": str(pid), "manual": True,
                          "scan": _scan_verdict(db, ctx, f"{body.title}\n{body.abstract}", "research_paper")})
    return p


def _from_record(pid: uuid.UUID, ctx: AuthContext, r: SourceRecord) -> ResearchPaper:
    return ResearchPaper(project_id=pid, title=r.title[:500], authors=list(r.authors), abstract=r.abstract,
                         published_date=r.published_date, doi=r.doi, url=r.url, venue=r.venue, license=r.license,
                         source=r.source.value, external_id=r.external_id, attribution=r.attribution,
                         retrieved_at=r.retrieved_at, added_by=ctx.user_id, tenant_id=ctx.tenant_id)


def import_papers(db: Session, ctx: AuthContext, request: Request, pid: uuid.UUID,
                  body: PaperImportIn) -> list[ResearchPaper]:
    """Server re-fetches each record by id. All-or-nothing: any failed lookup aborts with per-item details."""
    get_project(db, ctx, pid)
    srcs = seams.get_sources(request)
    fetched: list[tuple[Any, SourceRecord]] = []
    failures: list[dict[str, str]] = []
    for name, ext in dict.fromkeys((n, e) for n, e in body.items):
        s = srcs.get(name.value)
        if s is None:
            failures.append({"source": name.value, "external_id": ext, "status": "unavailable",
                             "detail": "adapter not installed"})
            continue
        if hasattr(s, "get_with_status"):
            rec, status, detail = s.get_with_status(ext)
        else:
            rec, status, detail = s.get(ext), SourceStatus.ok, ""
        if rec is None:
            failures.append({"source": name.value, "external_id": ext,
                             "status": status.value if status not in (SourceStatus.ok, SourceStatus.cached) else "not_found",
                             "detail": detail})
        else:
            fetched.append((name, rec))
    if failures:
        raise Unavailable("Some records could not be fetched; nothing was imported", details={"failures": failures})
    out: list[ResearchPaper] = []
    for _, rec in fetched:
        existing = db.execute(select(ResearchPaper).where(
            ResearchPaper.project_id == pid, ResearchPaper.tenant_id == ctx.tenant_id,
            ResearchPaper.retrieved_at.is_not(None),  # only a really fetched row counts as the same record
            ResearchPaper.source == rec.source.value, ResearchPaper.external_id == rec.external_id)).scalar_one_or_none()
        if existing is not None:
            out.append(existing)
            continue
        p = _from_record(pid, ctx, rec)
        db.add(p)
        db.flush()
        out.append(p)
        audit.record(db, ctx, "research.paper.import", resource_type="research_paper", resource_id=p.id,
                     details={"project_id": str(pid), "source": rec.source.value, "external_id": rec.external_id,
                              "scan": _scan_verdict(db, ctx, f"{p.title}\n{p.abstract}", "research_paper")})
    return out


def search_preview(db: Session, ctx: AuthContext, request: Request, pid: uuid.UUID,
                   body: SearchAndAddIn) -> SearchPreviewOut:
    get_project(db, ctx, pid)
    srcs = seams.get_sources(request)
    records: list[SourceRecord] = []
    errors: list[dict[str, Any]] = []
    for n in dict.fromkeys(body.sources):
        s = srcs.get(n.value)
        if s is None:
            errors.append({"source": n.value, "status": "disabled", "detail": "adapter not installed"})
            continue
        r = s.search(body.query, limit=body.limit)
        if r.status in (SourceStatus.ok, SourceStatus.cached):
            records.extend(r.records)
        else:
            errors.append({"source": n.value, "status": r.status.value, "detail": r.detail})
    return SearchPreviewOut(records=records, errors=errors)


def delete_paper(db: Session, ctx: AuthContext, paper_id: uuid.UUID) -> None:
    p = _paper(db, ctx, paper_id)
    dep = db.execute(select(func.count()).select_from(ResearchHypothesis).where(
        ResearchHypothesis.source_paper_id == paper_id, ResearchHypothesis.tenant_id == ctx.tenant_id)).scalar_one()
    if dep:
        raise Conflict("Paper is the source of a hypothesis; delete or re-source the hypothesis first",
                       details={"hypotheses": dep})
    pid = p.project_id
    db.execute(delete(ResearchCitation).where(
        ResearchCitation.tenant_id == ctx.tenant_id,
        or_(ResearchCitation.citing_paper_id == paper_id, ResearchCitation.cited_paper_id == paper_id)))
    db.execute(update(ResearchNote).where(ResearchNote.paper_id == paper_id,
                                          ResearchNote.tenant_id == ctx.tenant_id).values(paper_id=None))
    db.delete(p)
    db.flush()
    audit.record(db, ctx, "research.paper.delete", resource_type="research_paper", resource_id=paper_id,
                 details={"project_id": str(pid)})


# ---- citations -------------------------------------------------------------------------------------------------------
def list_citations(db: Session, ctx: AuthContext, pid: uuid.UUID) -> list[ResearchCitation]:
    get_project(db, ctx, pid)
    return list(db.execute(select(ResearchCitation).where(
        ResearchCitation.project_id == pid, ResearchCitation.tenant_id == ctx.tenant_id)
        .order_by(ResearchCitation.created_at, ResearchCitation.id)).scalars())


def add_citation(db: Session, ctx: AuthContext, pid: uuid.UUID, body: CitationCreate) -> ResearchCitation:
    get_project(db, ctx, pid)
    if body.citing_paper_id == body.cited_paper_id:
        raise ValidationFailed("A paper cannot cite itself")
    _paper(db, ctx, body.citing_paper_id, pid)
    _paper(db, ctx, body.cited_paper_id, pid)
    dup = db.execute(select(ResearchCitation.id).where(
        ResearchCitation.project_id == pid, ResearchCitation.tenant_id == ctx.tenant_id,
        ResearchCitation.citing_paper_id == body.citing_paper_id,
        ResearchCitation.cited_paper_id == body.cited_paper_id)).first()
    if dup:
        raise Conflict("Citation link already exists")
    c = ResearchCitation(project_id=pid, citing_paper_id=body.citing_paper_id, cited_paper_id=body.cited_paper_id,
                         context=body.context, tenant_id=ctx.tenant_id)
    db.add(c)
    db.flush()
    audit.record(db, ctx, "research.citation.add", resource_type="research_citation", resource_id=c.id,
                 details={"project_id": str(pid)})
    return c


# ---- notes -----------------------------------------------------------------------------------------------------------
def list_notes(db: Session, ctx: AuthContext, pid: uuid.UUID) -> list[ResearchNote]:
    get_project(db, ctx, pid)
    return list(db.execute(select(ResearchNote).where(
        ResearchNote.project_id == pid, ResearchNote.tenant_id == ctx.tenant_id)
        .order_by(ResearchNote.created_at.desc(), ResearchNote.id.desc())).scalars())


def add_note(db: Session, ctx: AuthContext, pid: uuid.UUID, body: NoteCreate) -> ResearchNote:
    get_project(db, ctx, pid)
    if body.paper_id:
        _paper(db, ctx, body.paper_id, pid)
    if body.hypothesis_id:
        _hypothesis(db, ctx, body.hypothesis_id, pid)
    n = ResearchNote(project_id=pid, paper_id=body.paper_id, hypothesis_id=body.hypothesis_id, body=body.body,
                     created_by=ctx.user_id, tenant_id=ctx.tenant_id)
    db.add(n)
    db.flush()
    audit.record(db, ctx, "research.note.add", resource_type="research_note", resource_id=n.id,
                 details={"project_id": str(pid), "size": len(body.body)})
    return n


def _note(db: Session, ctx: AuthContext, note_id: uuid.UUID) -> ResearchNote:
    n = db.execute(select(ResearchNote).where(ResearchNote.id == note_id,
                                              ResearchNote.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if n is None:
        raise NotFound("Note not found")
    return n


def update_note(db: Session, ctx: AuthContext, note_id: uuid.UUID, body: str) -> ResearchNote:
    n = _note(db, ctx, note_id)
    n.body = body
    db.flush()
    audit.record(db, ctx, "research.note.update", resource_type="research_note", resource_id=n.id,
                 details={"size": len(body)})
    return n


def delete_note(db: Session, ctx: AuthContext, note_id: uuid.UUID) -> None:
    n = _note(db, ctx, note_id)
    db.delete(n)
    db.flush()
    audit.record(db, ctx, "research.note.delete", resource_type="research_note", resource_id=note_id)


# ---- comparison (rule-based) -----------------------------------------------------------------------------------------
def _terms(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9\-]{3,}", text.lower()) if w not in _STOP}


def compare(db: Session, ctx: AuthContext, pid: uuid.UUID, body: CompareIn) -> ComparisonOut:
    get_project(db, ctx, pid)
    ids = list(dict.fromkeys(body.paper_ids))
    if len(ids) < 2:
        raise ValidationFailed("Provide at least two distinct papers")
    papers = [_paper(db, ctx, i, pid) for i in ids]
    rows: list[ComparisonRow] = []

    def norm(v: Any) -> Any:
        if isinstance(v, list):
            return tuple(sorted(x.strip().lower() for x in v))
        return v.strip().lower() if isinstance(v, str) else v

    for field in ("title", "authors", "published_date", "venue", "license", "doi"):
        vals = {str(p.id): (getattr(p, field).isoformat() if field == "published_date" and p.published_date
                            else getattr(p, field)) for p in papers}
        present = [norm(v) for v in vals.values() if v not in (None, "", [])]
        agree = (len(set(present)) == 1) if len(present) == len(papers) else None
        rows.append(ComparisonRow(field=field, values=vals, agree=agree))
    termsets = {str(p.id): _terms(p.abstract) for p in papers}
    shared = set.intersection(*termsets.values()) if all(termsets.values()) else set()
    rows.append(ComparisonRow(field="abstract_overlap", agree=None, values={
        k: (round(len(shared) / len(v), 4) if v else None) for k, v in termsets.items()}))
    notes = ["Rule-based lexical comparison of stored fields; it does not assess whether claims agree or are correct."]
    for p in papers:
        if not p.abstract:
            notes.append(f"Paper '{p.title[:80]}' has no stored abstract; abstract overlap is not computed.")
    cnt = Counter(t for s in termsets.values() for t in s)
    ranked = sorted(shared, key=lambda t: (-cnt[t], t))[:30]
    return ComparisonOut(paper_ids=ids, rows=rows, shared_terms=ranked, notes=notes)


# ---- hypotheses ------------------------------------------------------------------------------------------------------
def _hypothesis(db: Session, ctx: AuthContext, hid: uuid.UUID, pid: uuid.UUID | None = None) -> ResearchHypothesis:
    q = select(ResearchHypothesis).where(ResearchHypothesis.id == hid, ResearchHypothesis.tenant_id == ctx.tenant_id)
    if pid is not None:
        q = q.where(ResearchHypothesis.project_id == pid)
    h = db.execute(q).scalar_one_or_none()
    if h is None:
        raise NotFound("Hypothesis not found")
    return h


def hypothesis_out(h: ResearchHypothesis) -> dict[str, Any]:
    return {c: getattr(h, c) for c in ("id", "project_id", "statement", "origin", "status", "rationale",
                                       "source_paper_id", "generated_by_agent", "evidence", "status_history",
                                       "reviewed_by", "created_by", "created_at", "updated_at")}


def list_hypotheses(db: Session, ctx: AuthContext, pid: uuid.UUID, *, status: str | None,
                    origin: str | None) -> list[ResearchHypothesis]:
    get_project(db, ctx, pid)
    q = select(ResearchHypothesis).where(ResearchHypothesis.project_id == pid,
                                         ResearchHypothesis.tenant_id == ctx.tenant_id)
    if status:
        q = q.where(ResearchHypothesis.status == status)
    if origin:
        q = q.where(ResearchHypothesis.origin == origin)
    return list(db.execute(q.order_by(ResearchHypothesis.created_at.desc(), ResearchHypothesis.id.desc())).scalars())


def add_hypothesis(db: Session, ctx: AuthContext, pid: uuid.UUID, body: HypothesisCreate) -> ResearchHypothesis:
    get_project(db, ctx, pid)
    if body.origin == HypothesisOrigin.published:
        if body.source_paper_id is None:
            raise ValidationFailed("A published hypothesis requires source_paper_id")
        _paper(db, ctx, body.source_paper_id, pid)
        status = VerificationStatus.published
    else:
        if body.source_paper_id is not None:
            _paper(db, ctx, body.source_paper_id, pid)
        status = VerificationStatus.hypothesis  # generated/user proposals start untested
    if body.origin == HypothesisOrigin.aurora_generated and not body.generated_by_agent:
        raise ValidationFailed("aurora_generated hypotheses must name generated_by_agent")
    if body.origin != HypothesisOrigin.aurora_generated and body.generated_by_agent:
        raise ValidationFailed("generated_by_agent is only valid for aurora_generated hypotheses")
    h = ResearchHypothesis(project_id=pid, statement=body.statement, origin=body.origin.value, status=status.value,
                           rationale=body.rationale, source_paper_id=body.source_paper_id,
                           generated_by_agent=body.generated_by_agent, evidence=[],
                           status_history=[{"from": None, "to": status.value, "by": str(ctx.user_id),
                                            "at": utcnow().isoformat(), "note": "created"}],
                           created_by=ctx.user_id, tenant_id=ctx.tenant_id)
    db.add(h)
    db.flush()
    audit.record(db, ctx, "research.hypothesis.create", resource_type="research_hypothesis", resource_id=h.id,
                 details={"project_id": str(pid), "origin": h.origin, "status": h.status})
    return h


def _ref_uuid(ref: str, prefix: str) -> uuid.UUID | None:
    r = ref.strip()
    if r.lower().startswith(prefix + ":"):
        r = r[len(prefix) + 1:]
    try:
        return uuid.UUID(r)
    except ValueError:
        return None


def _resolves(db: Session, ctx: AuthContext, h: ResearchHypothesis, e: dict[str, Any]) -> bool:
    """An evidence link counts only if it resolves to a real, in-tenant, in-project, completed record."""
    kind, ref = e["kind"], str(e["ref"])
    if kind == "experiment":
        eid = _ref_uuid(ref, "experiment")
        if eid is None:
            return False
        from ..experiments.models import Experiment, ExperimentRun
        exp = db.execute(select(Experiment).where(Experiment.id == eid, Experiment.tenant_id == ctx.tenant_id,
                                                  Experiment.project_id == h.project_id)).scalar_one_or_none()
        if exp is None:
            return False
        # needs a succeeded, non-simulated run: simulated output is a model, not independent verification
        return db.execute(select(func.count()).select_from(ExperimentRun).where(
            ExperimentRun.experiment_id == eid, ExperimentRun.tenant_id == ctx.tenant_id,
            ExperimentRun.state == "succeeded", ExperimentRun.simulated.is_(False))).scalar_one() > 0
    if kind == "review":
        rid = _ref_uuid(ref, "review")
        if rid is None:
            return False
        from ..collab.models import CollabReviewItem
        item = db.execute(select(CollabReviewItem).where(CollabReviewItem.id == rid,
                                                         CollabReviewItem.tenant_id == ctx.tenant_id)).scalar_one_or_none()
        return (item is not None and item.status == "accepted" and item.ref_module == "research_lab"
                and item.ref_id in (str(h.project_id), str(h.id))
                and item.resolved_by is not None and item.resolved_by != h.created_by)
    return False


def _check_verify(db: Session, ctx: AuthContext, h: ResearchHypothesis, ev: list[dict[str, Any]]) -> None:
    if ctx.is_service:
        raise Forbidden("Only a human may mark a hypothesis verified", details={"reason": "service_context"})
    if not ctx.can(VERIFY_PERMISSION):
        raise Forbidden("Marking a hypothesis verified requires reviewer permission",
                        details={"required": [VERIFY_PERMISSION]}, code="permission_denied")
    if ctx.user_id == h.created_by:
        raise Forbidden("The creator of a hypothesis cannot verify it", details={"reason": "separation_of_duties"})
    if not ev or not any(e["kind"] in NON_PAPER_EVIDENCE for e in ev):
        raise ValidationFailed("verified requires at least one non-paper evidence link (experiment or review)",
                               details={"allowed_kinds": sorted(NON_PAPER_EVIDENCE)})
    bad = [{"kind": e["kind"], "ref": str(e["ref"])[:80]} for e in ev
           if e["kind"] in NON_PAPER_EVIDENCE and not _resolves(db, ctx, h, e)]
    if bad or not any(e["kind"] in NON_PAPER_EVIDENCE and _resolves(db, ctx, h, e) for e in ev):
        raise ValidationFailed("verified evidence must resolve to a succeeded real experiment run or an accepted review "
                               "in this project", details={"unresolved": bad})


def set_status(db: Session, ctx: AuthContext, hid: uuid.UUID, body: HypothesisStatusIn) -> ResearchHypothesis:
    h = _hypothesis(db, ctx, hid)
    new = body.status
    ev = [e.model_dump() for e in body.evidence]
    if new == VerificationStatus.verified:
        _check_verify(db, ctx, h, ev)
    if new == VerificationStatus.published and h.origin != HypothesisOrigin.published.value:
        raise ValidationFailed("Only hypotheses taken from a published paper can have status published")
    if new == VerificationStatus.experimental and not (body.note or ev):
        raise ValidationFailed("experimental requires a note or evidence describing the test")
    old = h.status
    if old == new.value and not ev:
        raise Conflict("Hypothesis already has this status")
    h.status = new.value
    h.evidence = [*h.evidence, *ev]
    h.status_history = [*h.status_history, {"from": old, "to": new.value, "by": str(ctx.user_id),
                                            "at": utcnow().isoformat(), "note": body.note}]
    if new == VerificationStatus.verified:
        h.reviewed_by = ctx.user_id
    elif old == VerificationStatus.verified.value:
        h.reviewed_by = None  # demotion clears the verification sign-off
    db.flush()
    audit.record(db, ctx, "research.hypothesis.status", resource_type="research_hypothesis", resource_id=h.id,
                 details={"from": old, "to": new.value, "evidence_kinds": sorted({e["kind"] for e in ev})})
    return h


# ---- review request --------------------------------------------------------------------------------------------------
def request_review(db: Session, ctx: AuthContext, pid: uuid.UUID) -> tuple[uuid.UUID, str]:
    p = get_project(db, ctx, pid)
    by_status = dict(db.execute(select(ResearchHypothesis.status, func.count()).where(
        ResearchHypothesis.project_id == pid, ResearchHypothesis.tenant_id == ctx.tenant_id)
        .group_by(ResearchHypothesis.status)).all())
    by_origin = dict(db.execute(select(ResearchHypothesis.origin, func.count()).where(
        ResearchHypothesis.project_id == pid, ResearchHypothesis.tenant_id == ctx.tenant_id)
        .group_by(ResearchHypothesis.origin)).all())
    detail = {"project_id": str(pid), "papers": _count(db, ResearchPaper, ctx.tenant_id, pid),
              "hypotheses_by_status": by_status, "hypotheses_by_origin": by_origin,
              "note": "Findings are unreviewed; nothing here is verified until a human records evidence."}
    rid, status = seams.enqueue_review(db, ctx, ref_id=pid, title=f"Research findings: {p.title[:150]}", detail=detail)
    audit.record(db, ctx, "research.project.review_request", resource_type="research_project", resource_id=pid,
                 details={"review_item_id": str(rid)})
    return rid, status
