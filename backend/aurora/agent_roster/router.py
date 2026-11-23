"""agent_roster routes (docs/CONTRACT.md, agent_roster table)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..contracts.agent_roster import InvokeIn, InvokeOut, RosterEntryOut, SeedOut
from ..contracts.common import AuthContext
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["agent_roster"])
_read = require_permissions("agents:read")
_manage = require_permissions("agents:manage")
_run = require_permissions("agents:run")


@router.get("/agent-roster", response_model=list[RosterEntryOut])
def list_roster(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[RosterEntryOut]:
    return service.list_roster(db, ctx)


@router.post("/agent-roster/seed", response_model=SeedOut)
def seed(ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> SeedOut:
    return service.seed(db, ctx)


@router.post("/agent-roster/{key}/invoke", response_model=InvokeOut)
def invoke(key: str, body: InvokeIn, ctx: AuthContext = Depends(_run),
           db: Session = Depends(get_tenant_db)) -> InvokeOut:
    return service.RUNTIME.invoke(db, ctx, key, body.input, context=body.context, run_id=body.run_id,
                                  model_id=body.model_id)
