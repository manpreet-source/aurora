"""Seams to earlier-phase modules that may be absent. Absent => honest `unavailable`, never invented data.

* Agent directory: key -> (enabled, may_delegate_to). Provider: agent_registry registers
  `registry.register_service("agent_directory", obj)` where `obj.lookup(db, ctx) -> dict[str, AgentInfo-like]`
  (anything with `.enabled` and `.may_delegate_to`). Tests register a stub.
* Review enqueuer: `collab.service.enqueue_review(...)` (resolved lazily) or a service named `review_enqueuer`.
"""

from __future__ import annotations

import importlib
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..errors import Unavailable

log = logging.getLogger("aurora.agent_messages")
SERVICE_DIRECTORY = "agent_directory"
SERVICE_REVIEW = "review_enqueuer"


@dataclass(frozen=True)
class AgentInfo:
    enabled: bool = True
    may_delegate_to: frozenset[str] = field(default_factory=frozenset)


def lookup_agents(db: Session, ctx: AuthContext) -> dict[str, AgentInfo]:
    svc = registry.get_service(SERVICE_DIRECTORY)
    if svc is None:
        raise Unavailable("Agent directory is unavailable (agent_registry not loaded)",
                          details={"capability": SERVICE_DIRECTORY})
    raw = svc.lookup(db, ctx)
    return {k: AgentInfo(bool(getattr(v, "enabled", True)), frozenset(getattr(v, "may_delegate_to", ()) or ()))
            for k, v in raw.items()}


def enqueue_review(db: Session, ctx: AuthContext, *, ref_id: uuid.UUID, title: str, detail: dict[str, Any]) -> uuid.UUID | None:
    """Return the review item id, or None when collab is unavailable / refuses (the conflict then stays `open`)."""
    svc = registry.get_service(SERVICE_REVIEW)
    try:
        if svc is not None:
            return svc.enqueue(db, ctx, ref_type="agent_conflict", ref_id=ref_id, title=title, detail=detail)
        mod = importlib.import_module("aurora.collab.service")
        fn = getattr(mod, "enqueue_review", None)
        if fn is None:
            return None
        res = fn(db, ctx, kind="agent_conflict", ref_type="agent_conflict", ref_id=ref_id, title=title, detail=detail)
        rid = getattr(res, "id", res)
        return rid if isinstance(rid, uuid.UUID) else None
    except Exception:  # noqa: BLE001 - review hook must never break the run
        log.warning("conflict review enqueue unavailable", exc_info=True)
        return None
