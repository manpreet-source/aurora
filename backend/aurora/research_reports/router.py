"""research_reports routes (docs/CONTRACT.md, research_reports table)."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..contracts.common import AuthContext, Page
from ..contracts.research_reports import (
    CitationCheckOut,
    ReportCreate,
    ReportListItem,
    ReportOut,
    ReportStatus,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import Conflict, NotFound, ValidationFailed
from ..pagination import paginate
from ..research_lab.models import ResearchHypothesis, ResearchNote, ResearchPaper, ResearchProject
from .builder import build_sections
from .citations import check_citations
from .export import render_markdown, render_pdf
from .models import ResearchReport
from .records import load_experiments, load_simulation_runs

router = APIRouter(tags=["research_reports"])
_read = require_permissions("research:read")
_report = require_permissions("research:report")


def _out(r: ResearchReport) -> ReportOut:
    return ReportOut.model_validate({
        "id": r.id, "project_id": r.project_id, "title": r.title, "status": r.status, "sections": r.sections,
        "citation_check": r.citation_check, "generated_from": r.generated_from, "created_by": r.created_by,
        "created_at": r.created_at})


def _get(db: Session, report_id: uuid.UUID, ctx: AuthContext) -> ResearchReport:
    r = db.execute(select(ResearchReport).where(ResearchReport.id == report_id,
                                                ResearchReport.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Report not found")
    return r


def _project_papers(db: Session, project_id: uuid.UUID, ctx: AuthContext) -> list[ResearchPaper]:
    return list(db.execute(select(ResearchPaper).where(ResearchPaper.project_id == project_id,
                                                       ResearchPaper.tenant_id == ctx.tenant_id)
                           .order_by(ResearchPaper.created_at, ResearchPaper.id)).scalars())


@router.post("/research/reports", response_model=ReportOut, status_code=201)
def create_report(body: ReportCreate, ctx: AuthContext = Depends(_report),
                  db: Session = Depends(get_tenant_db)) -> ReportOut:
    project = db.execute(select(ResearchProject).where(ResearchProject.id == body.project_id,
                                                       ResearchProject.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if project is None:
        raise NotFound("Research project not found")
    exp_ids = list(dict.fromkeys(body.experiment_ids))
    sim_ids = list(dict.fromkeys(body.simulation_run_ids))
    experiments = load_experiments(db, exp_ids)
    for e in experiments:
        if e.get("project_id") and e["project_id"] != str(project.id):
            raise ValidationFailed("Experiment belongs to a different project", details={"experiment_id": e["id"]})
    sim_runs = load_simulation_runs(db, sim_ids)
    papers = _project_papers(db, project.id, ctx)
    hyps = list(db.execute(select(ResearchHypothesis).where(ResearchHypothesis.project_id == project.id,
                                                            ResearchHypothesis.tenant_id == ctx.tenant_id)
                           .order_by(ResearchHypothesis.created_at, ResearchHypothesis.id)).scalars())
    notes = list(db.execute(select(ResearchNote).where(ResearchNote.project_id == project.id,
                                                       ResearchNote.tenant_id == ctx.tenant_id)
                            .order_by(ResearchNote.created_at, ResearchNote.id)).scalars())
    sections, gen = build_sections(project, papers, hyps, notes, experiments, sim_runs)
    check = check_citations([s.markdown for s in sections], papers)
    has_records = bool(papers or hyps or notes or experiments or sim_runs or project.objective.strip()
                       or project.methodology.strip())
    status = (ReportStatus.integrity_failed if not check.ok else ReportStatus.generated if has_records
              else ReportStatus.empty)
    row = ResearchReport(project_id=project.id, title=body.title or f"Report: {project.title}"[:300],
                         status=status.value, sections=[s.model_dump() for s in sections],
                         citation_check=check.model_dump(), generated_from=gen, experiment_ids=[str(i) for i in exp_ids],
                         simulation_run_ids=[str(i) for i in sim_ids], created_by=ctx.user_id)
    db.add(row)
    db.flush()
    audit.record(db, ctx, "research.report.create", resource_type="research_report", resource_id=row.id,
                 details={"project_id": str(project.id), "status": row.status, "generated_from": gen})
    return _out(row)


@router.get("/research/reports", response_model=Page[ReportListItem])
def list_reports(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, project_id: uuid.UUID | None = None,
                 ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[ReportListItem]:
    stmt = select(ResearchReport).where(ResearchReport.tenant_id == ctx.tenant_id)
    if project_id:
        stmt = stmt.where(ResearchReport.project_id == project_id)
    rows, nxt = paginate(db, stmt, ResearchReport, limit=limit, cursor=cursor)
    return Page[ReportListItem](items=[ReportListItem.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/research/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ReportOut:
    return _out(_get(db, report_id, ctx))


@router.get("/research/reports/{report_id}/export")
def export_report(report_id: uuid.UUID, format: Literal["md", "pdf"] = "md", ctx: AuthContext = Depends(_report),
                  db: Session = Depends(get_tenant_db)) -> Response:
    r = _get(db, report_id, ctx)
    if r.status == ReportStatus.integrity_failed.value:
        raise Conflict("Report failed citation integrity and cannot be exported", code="integrity_failed",
                       details={"unknown_citations": r.citation_check.get("unknown_citations", [])})
    args = (r.title, r.status, r.sections, r.citation_check, r.generated_from, r.created_at.isoformat())
    audit.record(db, ctx, "research.report.export", resource_type="research_report", resource_id=r.id,
                 details={"format": format})
    if format == "pdf":
        data, mt = render_pdf(*args), "application/pdf"
    else:
        data, mt = render_markdown(*args).encode("utf-8"), "text/markdown; charset=utf-8"
    return Response(content=data, media_type=mt,
                    headers={"Content-Disposition": f'attachment; filename="report-{r.id}.{format}"'})


@router.post("/research/reports/{report_id}/check-citations", response_model=CitationCheckOut)
def recheck(report_id: uuid.UUID, ctx: AuthContext = Depends(_report),
            db: Session = Depends(get_tenant_db)) -> CitationCheckOut:
    r = _get(db, report_id, ctx)
    papers = _project_papers(db, r.project_id, ctx)
    check = check_citations([s["markdown"] for s in r.sections], papers)
    if not check.ok:
        r.status = ReportStatus.integrity_failed.value
    elif r.status == ReportStatus.integrity_failed.value:
        r.status = ReportStatus.generated.value
    r.citation_check = check.model_dump()
    audit.record(db, ctx, "research.report.check_citations", resource_type="research_report", resource_id=r.id,
                 details={"ok": check.ok, "unknown": check.unknown_citations[:20], "status": r.status})
    return check


@router.delete("/research/reports/{report_id}", status_code=204)
def delete_report(report_id: uuid.UUID, ctx: AuthContext = Depends(_report),
                  db: Session = Depends(get_tenant_db)) -> Response:
    r = _get(db, report_id, ctx)
    db.delete(r)
    audit.record(db, ctx, "research.report.delete", resource_type="research_report", resource_id=r.id,
                 details={"project_id": str(r.project_id)})
    return Response(status_code=204)
