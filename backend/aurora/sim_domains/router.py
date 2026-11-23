"""sim_domains routes (read-only; docs/CONTRACT.md sim_domains table)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..contracts.common import AuthContext
from ..contracts.protocols import PLUGIN_SIM_DOMAIN
from ..contracts.sim_core import SimDomainOut
from ..deps import require_permissions
from ..errors import NotFound
from ..registry import get_plugin, list_plugins

router = APIRouter(tags=["sim_domains"])
_read = require_permissions("sim:read")


@router.get("/simulation/domains", response_model=list[SimDomainOut])
def list_domains(ctx: AuthContext = Depends(_read)) -> list[SimDomainOut]:
    return [d.describe() for _, d in sorted(list_plugins(PLUGIN_SIM_DOMAIN).items())]


@router.get("/simulation/domains/{name}", response_model=SimDomainOut)
def get_domain(name: str, ctx: AuthContext = Depends(_read)) -> SimDomainOut:
    d = get_plugin(PLUGIN_SIM_DOMAIN, name)
    if d is None:
        raise NotFound(f"Simulation domain '{name}' not found")
    return d.describe()
