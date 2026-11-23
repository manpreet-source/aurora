from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..contracts.common import AuthContext
from ..contracts.rls import RlsScriptOut, RlsStatusOut
from ..db import Base
from ..deps import require_permissions
from . import generator

router = APIRouter(prefix="/rls", tags=["rls"])


@router.get("/status", response_model=RlsStatusOut)
def get_status(request: Request, _ctx: AuthContext = Depends(require_permissions("security:read"))) -> RlsStatusOut:
    return generator.build_status(Base.metadata, dialect=request.app.state.engine.dialect.name,
                                  binding_enabled=bool(getattr(request.app.state, "rls_binding_enabled", False)))


@router.get("/script", response_model=RlsScriptOut)
def get_script(_ctx: AuthContext = Depends(require_permissions("security:manage"))) -> RlsScriptOut:
    return generator.generate_script(Base.metadata)
