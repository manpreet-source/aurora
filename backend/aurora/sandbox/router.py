"""Sandbox routes (docs/CONTRACT.md, sandbox table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from ..audit import service as audit  # noqa: F401  (mutations are audited inside the service)
from ..contracts.common import AuthContext, Page
from ..contracts.sandbox import (
    AnalyzeIn,
    SandboxArtifactOut,
    SandboxCapabilitiesOut,
    SandboxRequest,
    SandboxRunIn,
    SandboxRunOut,
    StaticAnalysisOut,
)
from ..deps import get_tenant_db, require_permissions
from . import analysis
from .service import SandboxService, cpu_for

router = APIRouter(prefix="/sandbox", tags=["sandbox"])
_read = require_permissions("sandbox:read")
_run = require_permissions("sandbox:run")
_manage = require_permissions("sandbox:manage")


def _svc(request: Request) -> SandboxService:
    svc = getattr(request.app.state, "sandbox_service", None)
    if svc is None:
        svc = request.app.state.sandbox_service = SandboxService(request.app.state.settings)
    return svc  # type: ignore[no-any-return]


@router.get("/capabilities", response_model=SandboxCapabilitiesOut)
def capabilities(request: Request, ctx: AuthContext = Depends(_read)) -> SandboxCapabilitiesOut:
    return _svc(request).capabilities()


@router.post("/analyze", response_model=StaticAnalysisOut)
def analyze(body: AnalyzeIn, ctx: AuthContext = Depends(_run)) -> StaticAnalysisOut:
    return analysis.analyze(body.code)


@router.post("/runs", response_model=SandboxRunOut, status_code=201)
def create_run(body: SandboxRunIn, request: Request, ctx: AuthContext = Depends(_run),
               db: Session = Depends(get_tenant_db)) -> SandboxRunOut:
    # HTTP callers can never pick an internal purpose (eval/innovation/evolution/training are in-process only, and
    # `sandbox.run.eval` is an ALLOW policy) and can never switch static analysis off.
    data = body.model_dump(exclude={"approval_id", "purpose", "static_analysis"})
    req = SandboxRequest(**data, purpose="manual", static_analysis=True, cpu_seconds=cpu_for(body.timeout_seconds))
    return _svc(request).run(db, ctx, req, approval_id=body.approval_id)


@router.get("/runs", response_model=Page[SandboxRunOut])
def list_runs(request: Request, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
              status: str | None = None, purpose: str | None = None, ctx: AuthContext = Depends(_read),
              db: Session = Depends(get_tenant_db)) -> Page[SandboxRunOut]:
    return _svc(request).list(db, ctx, limit=limit, cursor=cursor, status=status, purpose=purpose)


@router.get("/runs/{run_id}", response_model=SandboxRunOut)
def get_run(run_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_read),
            db: Session = Depends(get_tenant_db)) -> SandboxRunOut:
    return _svc(request).get(db, ctx, run_id)


@router.get("/runs/{run_id}/artifacts", response_model=list[SandboxArtifactOut])
def list_artifacts(run_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_read),
                   db: Session = Depends(get_tenant_db)) -> list[SandboxArtifactOut]:
    return _svc(request).artifacts(db, ctx, run_id)


@router.get("/runs/{run_id}/artifacts/{name}")
def download_artifact(run_id: uuid.UUID, name: str, request: Request, ctx: AuthContext = Depends(_read),
                      db: Session = Depends(get_tenant_db)) -> Response:
    data = _svc(request).artifact_bytes(db, ctx, run_id, name)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"',
                             "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> Response:
    _svc(request).delete(db, ctx, run_id)
    return Response(status_code=204)
