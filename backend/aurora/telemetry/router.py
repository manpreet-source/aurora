from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from ..contracts.common import AuthContext
from ..contracts.telemetry import GpuMetricsOut, TelemetryStatusOut
from ..deps import require_permissions
from . import gpu, service

router = APIRouter(prefix="/telemetry", tags=["telemetry"])
_read = require_permissions("observability:read")


@router.get("/status", response_model=TelemetryStatusOut)
def get_status(_ctx: AuthContext = Depends(_read)) -> TelemetryStatusOut:
    return service.status()


@router.get("/gpu", response_model=GpuMetricsOut)
def get_gpu(_ctx: AuthContext = Depends(_read)) -> GpuMetricsOut:
    return gpu.collect()


@router.get("/metrics", response_class=PlainTextResponse)
def get_metrics(_ctx: AuthContext = Depends(_read)) -> PlainTextResponse:
    return PlainTextResponse(service.render_metrics(), media_type="text/plain; version=0.0.4; charset=utf-8")
