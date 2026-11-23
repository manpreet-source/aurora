from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from . import service


def _overview(db: Session, ctx: AuthContext) -> dict[str, Any]:
    total, last = service.stats(db, ctx.tenant_id)
    v = service.verify_chain(db, ctx.tenant_id)
    return {"chain_valid": v.valid, "events_total": total, "last_event_at": last}


def install(app: FastAPI) -> None:
    registry.register_overview_contributor("audit", _overview)
