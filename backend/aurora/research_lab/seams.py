"""Seams to optional modules (research_sources adapters, collab review queue). Absent => honest `unavailable`."""

from __future__ import annotations

import importlib
import logging
import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..errors import Unavailable

log = logging.getLogger("aurora.research_lab")


def get_sources(request: Request) -> dict[str, Any]:
    """Adapters by name (same cache the research_sources module uses; tests pre-seed `app.state.research_sources`)."""
    try:
        mod = importlib.import_module("aurora.research_sources.router")
        return dict(mod.get_sources(request))
    except Exception:  # noqa: BLE001
        log.warning("research_sources unavailable", exc_info=True)
        return dict(getattr(request.app.state, "research_sources", None) or {})


def enqueue_review(db: Session, ctx: AuthContext, *, ref_id: uuid.UUID, title: str, detail: dict[str, Any]) -> tuple[uuid.UUID, str]:
    """(review_item_id, status). Raises Unavailable when the collab review queue is not loaded."""
    svc = registry.get_service("review_enqueuer")
    res: Any = None
    try:
        if svc is not None:
            res = svc.enqueue(db, ctx, ref_type="research_project", ref_id=ref_id, title=title, detail=detail)
        else:
            fn = getattr(importlib.import_module("aurora.collab.service"), "enqueue_review", None)
            if fn is not None:
                res = fn(db, ctx, kind="research_project", ref_type="research_project", ref_id=ref_id, title=title,
                         detail=detail)
    except Unavailable:
        raise
    except Exception:  # noqa: BLE001
        log.warning("review enqueue failed", exc_info=True)
        res = None
    rid = getattr(res, "id", res)
    if not isinstance(rid, uuid.UUID):
        raise Unavailable("Review queue is unavailable (collab not loaded)", details={"capability": "collab.review"})
    return rid, str(getattr(res, "status", "pending"))
