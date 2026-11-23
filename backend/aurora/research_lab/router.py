"""research_lab routes (docs/CONTRACT.md, research_lab table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.research_lab import (
    CitationCreate,
    CitationOut,
    CompareIn,
    ComparisonOut,
    HypothesisCreate,
    HypothesisOrigin,
    HypothesisOut,
    HypothesisStatusIn,
    NoteCreate,
    NoteOut,
    NoteUpdate,
    PaperCreate,
    PaperImportIn,
    PaperOut,
    ProjectCreate,
    ProjectOut,
    ProjectStatus,
    ProjectUpdate,
    ReviewRequestOut,
    SearchAndAddIn,
    SearchPreviewOut,
    VerificationStatus,
)
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["research_lab"])
_read = require_permissions("research:read")
_write = require_permissions("research:write")
_source = require_permissions("research:source")
P = "/research"


@router.get(f"{P}/projects", response_model=Page[ProjectOut])
def list_projects(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, status: ProjectStatus | None = None,
                  q: str | None = Query(None, max_length=200), ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[ProjectOut]:
    rows, nxt = svc.list_projects(db, ctx, limit=limit, cursor=cursor, status=status.value if status else None, q=q)
    return Page[ProjectOut](items=[ProjectOut(**svc.project_out(db, ctx, r)) for r in rows], next_cursor=nxt)


@router.post(f"{P}/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, ctx: AuthContext = Depends(_write),
                   db: Session = Depends(get_tenant_db)) -> ProjectOut:
    return ProjectOut(**svc.project_out(db, ctx, svc.create_project(db, ctx, body)))


@router.get(f"{P}/projects/{{pid}}", response_model=ProjectOut)
def get_project(pid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> ProjectOut:
    return ProjectOut(**svc.project_out(db, ctx, svc.get_project(db, ctx, pid)))


@router.patch(f"{P}/projects/{{pid}}", response_model=ProjectOut)
def update_project(pid: uuid.UUID, body: ProjectUpdate, ctx: AuthContext = Depends(_write),
                   db: Session = Depends(get_tenant_db)) -> ProjectOut:
    return ProjectOut(**svc.project_out(db, ctx, svc.update_project(db, ctx, pid, body)))


@router.get(f"{P}/projects/{{pid}}/papers", response_model=Page[PaperOut])
def list_papers(pid: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> Page[PaperOut]:
    rows, nxt = svc.list_papers(db, ctx, pid, limit=limit, cursor=cursor)
    return Page[PaperOut](items=[PaperOut(**svc.paper_out(r)) for r in rows], next_cursor=nxt)


@router.post(f"{P}/projects/{{pid}}/papers", response_model=PaperOut, status_code=201)
def add_paper(pid: uuid.UUID, body: PaperCreate, ctx: AuthContext = Depends(_write),
              db: Session = Depends(get_tenant_db)) -> PaperOut:
    return PaperOut(**svc.paper_out(svc.add_paper(db, ctx, pid, body)))


@router.post(f"{P}/projects/{{pid}}/papers/import", response_model=list[PaperOut], status_code=201)
def import_papers(pid: uuid.UUID, body: PaperImportIn, request: Request, ctx: AuthContext = Depends(_source),
                  db: Session = Depends(get_tenant_db)) -> list[PaperOut]:
    return [PaperOut(**svc.paper_out(p)) for p in svc.import_papers(db, ctx, request, pid, body)]


@router.post(f"{P}/projects/{{pid}}/papers/search-preview", response_model=SearchPreviewOut)
def search_preview(pid: uuid.UUID, body: SearchAndAddIn, request: Request, ctx: AuthContext = Depends(_source),
                   db: Session = Depends(get_tenant_db)) -> SearchPreviewOut:
    return svc.search_preview(db, ctx, request, pid, body)


@router.delete(f"{P}/papers/{{paper_id}}", status_code=204)
def delete_paper(paper_id: uuid.UUID, ctx: AuthContext = Depends(_write),
                 db: Session = Depends(get_tenant_db)) -> Response:
    svc.delete_paper(db, ctx, paper_id)
    return Response(status_code=204)


@router.get(f"{P}/projects/{{pid}}/citations", response_model=list[CitationOut])
def list_citations(pid: uuid.UUID, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> list[CitationOut]:
    return [CitationOut.model_validate(c) for c in svc.list_citations(db, ctx, pid)]


@router.post(f"{P}/projects/{{pid}}/citations", response_model=CitationOut, status_code=201)
def add_citation(pid: uuid.UUID, body: CitationCreate, ctx: AuthContext = Depends(_write),
                 db: Session = Depends(get_tenant_db)) -> CitationOut:
    return CitationOut.model_validate(svc.add_citation(db, ctx, pid, body))


@router.get(f"{P}/projects/{{pid}}/notes", response_model=list[NoteOut])
def list_notes(pid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[NoteOut]:
    return [NoteOut.model_validate(n) for n in svc.list_notes(db, ctx, pid)]


@router.post(f"{P}/projects/{{pid}}/notes", response_model=NoteOut, status_code=201)
def add_note(pid: uuid.UUID, body: NoteCreate, ctx: AuthContext = Depends(_write),
             db: Session = Depends(get_tenant_db)) -> NoteOut:
    return NoteOut.model_validate(svc.add_note(db, ctx, pid, body))


@router.patch(f"{P}/notes/{{note_id}}", response_model=NoteOut)
def update_note(note_id: uuid.UUID, body: NoteUpdate, ctx: AuthContext = Depends(_write),
                db: Session = Depends(get_tenant_db)) -> NoteOut:
    return NoteOut.model_validate(svc.update_note(db, ctx, note_id, body.body))


@router.delete(f"{P}/notes/{{note_id}}", status_code=204)
def delete_note(note_id: uuid.UUID, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> Response:
    svc.delete_note(db, ctx, note_id)
    return Response(status_code=204)


@router.post(f"{P}/projects/{{pid}}/compare", response_model=ComparisonOut)
def compare(pid: uuid.UUID, body: CompareIn, ctx: AuthContext = Depends(_read),
            db: Session = Depends(get_tenant_db)) -> ComparisonOut:
    return svc.compare(db, ctx, pid, body)


@router.get(f"{P}/projects/{{pid}}/hypotheses", response_model=list[HypothesisOut])
def list_hypotheses(pid: uuid.UUID, status: VerificationStatus | None = None, origin: HypothesisOrigin | None = None,
                    ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[HypothesisOut]:
    rows = svc.list_hypotheses(db, ctx, pid, status=status.value if status else None,
                               origin=origin.value if origin else None)
    return [HypothesisOut(**svc.hypothesis_out(h)) for h in rows]


@router.post(f"{P}/projects/{{pid}}/hypotheses", response_model=HypothesisOut, status_code=201)
def add_hypothesis(pid: uuid.UUID, body: HypothesisCreate, ctx: AuthContext = Depends(_write),
                   db: Session = Depends(get_tenant_db)) -> HypothesisOut:
    return HypothesisOut(**svc.hypothesis_out(svc.add_hypothesis(db, ctx, pid, body)))


@router.post(f"{P}/hypotheses/{{hid}}/status", response_model=HypothesisOut)
def set_status(hid: uuid.UUID, body: HypothesisStatusIn, ctx: AuthContext = Depends(_write),
               db: Session = Depends(get_tenant_db)) -> HypothesisOut:
    return HypothesisOut(**svc.hypothesis_out(svc.set_status(db, ctx, hid, body)))


@router.post(f"{P}/projects/{{pid}}/review-request", response_model=ReviewRequestOut, status_code=201)
def review_request(pid: uuid.UUID, ctx: AuthContext = Depends(_write),
                   db: Session = Depends(get_tenant_db)) -> ReviewRequestOut:
    rid, status = svc.request_review(db, ctx, pid)
    return ReviewRequestOut(review_item_id=rid, status=status)
