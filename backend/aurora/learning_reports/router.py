"""learning_reports routes (docs/CONTRACT.md, learning_reports table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..contracts.common import AuthContext, Page
from ..contracts.learning_reports import (
    LearningReportCreate,
    LearningReportListItem,
    LearningReportOut,
    Period,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import NotFound
from ..pagination import paginate
from .builder import render_markdown
from .models import LearningReport
from .service import generate_report

router = APIRouter(tags=["learning_reports"])
_read = require_permissions("learning:read")
_run = require_permissions("learning:run")


def _out(r: LearningReport) -> LearningReportOut:
    return LearningReportOut.model_validate({
        "id": r.id, "period": r.period, "period_start": r.period_start, "period_end": r.period_end, "empty": r.empty,
        "summary": r.summary, "metrics": r.metrics, "sections": r.sections, "created_by": r.created_by,
        "created_at": r.created_at})


def _get(db: Session, report_id: uuid.UUID, ctx: AuthContext) -> LearningReport:
    r = db.execute(select(LearningReport).where(LearningReport.id == report_id,
                                                LearningReport.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if r is None:
        raise NotFound("Learning report not found")
    return r


@router.post("/learning/reports", response_model=LearningReportOut, status_code=201)
def create_report(body: LearningReportCreate, ctx: AuthContext = Depends(_run),
                  db: Session = Depends(get_tenant_db)) -> LearningReportOut:
    row = generate_report(db, ctx.tenant_id, body.period, body.anchor_date, ctx.user_id)
    audit.record(db, ctx, "learning.report.create", resource_type="learning_report", resource_id=row.id,
                 details={"period": row.period, "empty": row.empty, "period_end": row.period_end.isoformat()})
    return _out(row)


@router.get("/learning/reports", response_model=Page[LearningReportListItem])
def list_reports(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, period: Period | None = None,
                 ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[LearningReportListItem]:
    stmt = select(LearningReport).where(LearningReport.tenant_id == ctx.tenant_id)
    if period:
        stmt = stmt.where(LearningReport.period == period.value)
    rows, nxt = paginate(db, stmt, LearningReport, limit=limit, cursor=cursor)
    return Page[LearningReportListItem](items=[LearningReportListItem.model_validate(r, from_attributes=True) for r in rows],
                                        next_cursor=nxt)


@router.get("/learning/reports/{report_id}", response_model=LearningReportOut)
def get_report(report_id: uuid.UUID, ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> LearningReportOut:
    return _out(_get(db, report_id, ctx))


@router.get("/learning/reports/{report_id}/export")
def export_report(report_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Response:
    r = _get(db, report_id, ctx)
    md = render_markdown(f"Learning report ({r.period})", r.period, r.period_start, r.period_end, r.empty, r.summary,
                         r.metrics, r.sections, r.created_at)
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="learning-report-{r.period}-{r.id}.md"',
                             "X-Content-Type-Options": "nosniff"})
