"""Read-only intelligence registry routes (mounted at /api/v1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from aurora.contracts.common import AuthContext
from aurora.contracts.intelligence import IntelligenceModuleOut
from aurora.deps import require_permissions

from .hooks import get_registry

router = APIRouter(tags=["intelligence"])


@router.get("/intelligence/modules", response_model=list[IntelligenceModuleOut])
def list_modules(request: Request, _: AuthContext = Depends(require_permissions("system:read"))
                 ) -> list[IntelligenceModuleOut]:
    return [IntelligenceModuleOut(**row) for row in get_registry(request.app).snapshot()]
