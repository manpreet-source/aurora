from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..contracts.audit import AuditEventOut, AuditVerifyOut
from ..contracts.common import AuthContext, Page
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["audit"])


@router.get("/audit/events", response_model=Page[AuditEventOut])
def list_events(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = None, actor_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=128), resource_type: str | None = Query(None, max_length=64),
    resource_id: str | None = Query(None, max_length=128),
    outcome: str | None = Query(None, pattern="^(success|failure|denied)$"),
    since: datetime | None = None, until: datetime | None = None,
    ctx: AuthContext = Depends(require_permissions("audit:read")), db: Session = Depends(get_tenant_db),
) -> Page[AuditEventOut]:
    rows, nxt = service.query_events(db, ctx.tenant_id, limit=limit, cursor=cursor, actor_id=actor_id,
                                     action=action, resource_type=resource_type, resource_id=resource_id,
                                     outcome=outcome, since=since, until=until)
    return Page[AuditEventOut](items=[AuditEventOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/audit/verify", response_model=AuditVerifyOut)
def verify(ctx: AuthContext = Depends(require_permissions("audit:read")),
           db: Session = Depends(get_tenant_db)) -> AuditVerifyOut:
    return service.verify_chain(db, ctx.tenant_id)
