"""agent_analytics routes (mounted at /api/v1). Read-only: no audit events required."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from aurora.contracts.agent_analytics import AgentStatsList, AgentStatsOut, CompareIn, CompareOut
from aurora.contracts.common import AuthContext
from aurora.deps import get_tenant_db, require_permissions

from . import service

router = APIRouter(tags=["agent_analytics"])


@router.get("/agent-analytics/agents", response_model=AgentStatsList)
def list_agents(since: datetime | None = None, until: datetime | None = None,
                ctx: AuthContext = Depends(require_permissions("agents:read")),
                db: Session = Depends(get_tenant_db)) -> AgentStatsList:
    return service.list_stats(db, ctx.tenant_id, since, until)


@router.post("/agent-analytics/compare", response_model=CompareOut)
def compare(body: CompareIn, ctx: AuthContext = Depends(require_permissions("agents:read")),
            db: Session = Depends(get_tenant_db)) -> CompareOut:
    return service.compare(db, ctx.tenant_id, body)


@router.get("/agent-analytics/agents/{key}", response_model=AgentStatsOut)
def get_agent(key: str, since: datetime | None = None, until: datetime | None = None,
              ctx: AuthContext = Depends(require_permissions("agents:read")),
              db: Session = Depends(get_tenant_db)) -> AgentStatsOut:
    return service.agent_stats(db, ctx.tenant_id, key, since, until)
