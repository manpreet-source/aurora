"""innovation routes (docs/CONTRACT.md, innovation table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.innovation import (
    AdvanceIn,
    ArtifactCreate,
    ArtifactOut,
    IdeaCreate,
    IdeaOut,
    PrototypeRunIn,
    ReleaseRecordOut,
    ReviewDecisionIn,
)
from ..contracts.sandbox import SandboxRunOut
from ..deps import get_tenant_db, require_permissions
from . import service as svc

router = APIRouter(tags=["innovation"])
_read = require_permissions("innovation:read")
_write = require_permissions("innovation:write")
_approve = require_permissions("innovation:approve")
P = "/innovation"


@router.post(f"{P}/ideas", response_model=IdeaOut, status_code=201)
def create_idea(body: IdeaCreate, ctx: AuthContext = Depends(_write), db: Session = Depends(get_tenant_db)) -> IdeaOut:
    return svc.create_idea(db, ctx, body)


@router.get(f"{P}/ideas", response_model=Page[IdeaOut])
def list_ideas(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, stage: str | None = None,
               q: str | None = Query(None, max_length=200), ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> Page[IdeaOut]:
    rows, nxt = svc.list_ideas(db, ctx, limit=limit, cursor=cursor, stage=stage, q=q)
    return Page[IdeaOut](items=[svc.idea_out(db, r) for r in rows], next_cursor=nxt)


@router.get(f"{P}/ideas/{{iid}}", response_model=IdeaOut)
def get_idea(iid: uuid.UUID, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> IdeaOut:
    return svc.idea_out(db, svc.get_idea(db, ctx, iid))


@router.post(f"{P}/ideas/{{iid}}/advance", response_model=IdeaOut)
def advance(iid: uuid.UUID, body: AdvanceIn, ctx: AuthContext = Depends(_write),
            db: Session = Depends(get_tenant_db)) -> IdeaOut:
    return svc.advance(db, ctx, iid, body)


@router.post(f"{P}/ideas/{{iid}}/artifacts", response_model=ArtifactOut, status_code=201)
def add_artifact(iid: uuid.UUID, body: ArtifactCreate, ctx: AuthContext = Depends(_write),
                 db: Session = Depends(get_tenant_db)) -> ArtifactOut:
    return svc.add_artifact(db, ctx, iid, body)


@router.get(f"{P}/ideas/{{iid}}/artifacts", response_model=list[ArtifactOut])
def list_artifacts(iid: uuid.UUID, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> list[ArtifactOut]:
    return svc.list_artifacts(db, ctx, iid)


@router.get(f"{P}/artifacts/{{artifact_id}}/content")
def artifact_content(artifact_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                     db: Session = Depends(get_tenant_db)) -> PlainTextResponse:
    return PlainTextResponse(svc.artifact_content(db, ctx, artifact_id),
                             headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@router.post(f"{P}/ideas/{{iid}}/prototype-run", response_model=SandboxRunOut, status_code=201)
def prototype_run(iid: uuid.UUID, body: PrototypeRunIn, ctx: AuthContext = Depends(_write),
                  db: Session = Depends(get_tenant_db)) -> SandboxRunOut:
    return svc.prototype_run(db, ctx, iid, body)


@router.post(f"{P}/ideas/{{iid}}/review", response_model=IdeaOut)
def review(iid: uuid.UUID, body: ReviewDecisionIn, ctx: AuthContext = Depends(_approve),
           db: Session = Depends(get_tenant_db)) -> IdeaOut:
    return svc.review(db, ctx, iid, body)


@router.get(f"{P}/ideas/{{iid}}/release-record", response_model=ReleaseRecordOut)
def release_record(iid: uuid.UUID, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> ReleaseRecordOut:
    return svc.release_record(db, ctx, iid)
