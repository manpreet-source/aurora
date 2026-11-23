"""quantum_providers routes (mounted at /api/v1). Compute-only: no persisted state, so no audit-bearing mutations."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..contracts.common import AuthContext
from ..contracts.quantum_providers import (
    CrossCheckIn,
    CrossCheckOut,
    ProviderCapabilityOut,
    ProviderOut,
    VqeIn,
    VqeOut,
)
from ..deps import require_permissions
from ..errors import NotFound, ValidationFailed
from . import service
from .providers import get_providers

router = APIRouter(tags=["quantum_providers"])


@router.get("/quantum/providers", response_model=list[ProviderOut])
def list_providers(ctx: AuthContext = Depends(require_permissions("quantum:read"))) -> list[ProviderOut]:
    return [p.info() for p in get_providers().values()]


@router.post("/quantum/providers/crosscheck", response_model=CrossCheckOut)
def crosscheck(body: CrossCheckIn, ctx: AuthContext = Depends(require_permissions("quantum:run"))) -> CrossCheckOut:
    return service.crosscheck(body)


@router.get("/quantum/providers/{name}/capabilities", response_model=ProviderCapabilityOut)
def capabilities(name: str, ctx: AuthContext = Depends(require_permissions("quantum:read"))) -> ProviderCapabilityOut:
    p = get_providers().get(name)
    if p is None:
        raise NotFound("provider not found")
    return p.capabilities()


@router.post("/quantum/vqe/demo", response_model=VqeOut)
def vqe_demo(body: VqeIn, ctx: AuthContext = Depends(require_permissions("quantum:run"))) -> VqeOut:
    try:
        return service.vqe(body)
    except ValueError as e:
        raise ValidationFailed(str(e)) from e
