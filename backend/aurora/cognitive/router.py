"""cognitive routes (docs/CONTRACT.md, cognitive table)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.cognitive import (
    CalibrationOut,
    KnowledgeLimitIn,
    KnowledgeLimitOut,
    RecognisedError,
    ResearchEntryCreate,
    ResearchEntryOut,
    SelfAssessmentOut,
    TraceSummaryIn,
    TraceSummaryOut,
    UncertaintyIn,
    UncertaintyOut,
)
from ..contracts.common import AuthContext
from ..deps import get_tenant_db, require_permissions
from . import calibration, service

router = APIRouter(tags=["cognitive"])
_read = require_permissions("cognitive:read")
_run = require_permissions("cognitive:run")


@router.get("/cognitive/self-assessment", response_model=SelfAssessmentOut)
def self_assessment(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> SelfAssessmentOut:
    return service.self_assessment(db, ctx)


@router.post("/cognitive/uncertainty", response_model=UncertaintyOut)
def uncertainty(body: UncertaintyIn, ctx: AuthContext = Depends(_run), db: Session = Depends(get_tenant_db)) -> UncertaintyOut:
    return service.estimate_uncertainty(db, ctx, body)


@router.get("/cognitive/calibration", response_model=CalibrationOut)
def get_calibration(min_samples: int = Query(calibration.DEFAULT_MIN_SAMPLES, ge=1, le=10_000),
                    ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> CalibrationOut:
    return service.calibration_report(db, ctx, min_samples)


@router.post("/cognitive/knowledge-limits", response_model=KnowledgeLimitOut)
def knowledge_limits(body: KnowledgeLimitIn, ctx: AuthContext = Depends(_run),
                     db: Session = Depends(get_tenant_db)) -> KnowledgeLimitOut:
    return service.knowledge_limits(db, ctx, body)


@router.post("/cognitive/trace-summary", response_model=TraceSummaryOut)
def trace_summary(body: TraceSummaryIn, ctx: AuthContext = Depends(_run),
                  db: Session = Depends(get_tenant_db)) -> TraceSummaryOut:
    return service.trace_summary(db, ctx, body)


@router.get("/cognitive/errors", response_model=list[RecognisedError])
def errors(limit: int = Query(50, ge=1, le=200), ctx: AuthContext = Depends(_read),
           db: Session = Depends(get_tenant_db)) -> list[RecognisedError]:
    return service.recognised_errors(db, ctx, limit)


@router.get("/cognitive/research-registry", response_model=list[ResearchEntryOut])
def list_registry(limit: int = Query(100, ge=1, le=500), ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> list[ResearchEntryOut]:
    return service.list_entries(db, ctx, limit)


@router.post("/cognitive/research-registry", response_model=ResearchEntryOut, status_code=201)
def add_registry(body: ResearchEntryCreate, ctx: AuthContext = Depends(_run),
                 db: Session = Depends(get_tenant_db)) -> ResearchEntryOut:
    return service.create_entry(db, ctx, body)
