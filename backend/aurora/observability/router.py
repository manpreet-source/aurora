from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from ..contracts.common import AuthContext
from ..contracts.observability import LiveOut, ModuleHealthOut, ReadyOut
from ..deps import require_permissions
from . import metrics, service

router = APIRouter(tags=["observability"])


@router.get("/health/live", response_model=LiveOut)
def live() -> LiveOut:
    return LiveOut()


@router.get("/health/ready", response_model=ReadyOut,
            responses={503: {"model": ReadyOut, "description": "A required dependency is down"}})
def ready(request: Request) -> JSONResponse:
    out = service.readiness(request.app)
    # 503 only when a hard dependency is down so orchestrators stop routing; degraded stays 200.
    return JSONResponse(out.model_dump(mode="json"), status_code=503 if out.status == "down" else 200)


@router.get("/health/modules", response_model=list[ModuleHealthOut])
def modules(request: Request, _ctx: AuthContext = Depends(require_permissions("observability:read"))
            ) -> list[ModuleHealthOut]:
    return service.module_health(request.app)


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus(_ctx: AuthContext = Depends(require_permissions("observability:read"))) -> PlainTextResponse:
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4; charset=utf-8")
