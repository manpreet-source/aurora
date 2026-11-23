"""Lazily-resolved wiring to lower-layer / sibling modules (conversations, gateway_routing, memory, security,
uploads, budgets, audit, observability). A module that is not installed is skipped or reported `unavailable`
(never faked). Tests inject namespaces with `override(name, obj)`."""

from __future__ import annotations

import importlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from types import ModuleType
from typing import Any

from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.security import StopScope as _StopScope
from aurora.errors import Unavailable

_STOP_GENERATION = _StopScope.generation
log = logging.getLogger("aurora.chat_stream")
_overrides: dict[str, Any] = {}
_missing_logged: set[str] = set()


def override(name: str, obj: Any | None) -> None:
    """Replace the `aurora.<name>.service` module with `obj` (tests). None removes the override."""
    if obj is None:
        _overrides.pop(name, None)
    else:
        _overrides[name] = obj


def clear_overrides() -> None:
    _overrides.clear()


def _svc(name: str) -> Any | None:
    if name in _overrides:
        return _overrides[name]
    full = f"aurora.{name}.service"
    try:
        mod: ModuleType = importlib.import_module(full)
        return mod
    except ModuleNotFoundError as exc:
        if exc.name and (full == exc.name or full.startswith(exc.name + ".")):
            if name not in _missing_logged:
                _missing_logged.add(name)
                log.warning("optional module %s is not installed; related features are unavailable", name)
            return None
        raise


def _require(name: str) -> Any:
    mod = _svc(name)
    if mod is None:
        raise Unavailable(f"The {name} module is not available")
    return mod


# ---- conversations ---------------------------------------------------------------------------------------------
@dataclass
class ConvView:
    id: uuid.UUID
    title: str
    model_id: uuid.UUID | None
    system_prompt: str | None


@dataclass
class MsgView:
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    status: str
    parent_id: uuid.UUID | None
    model_name: str | None
    provider_kind: str | None
    simulated: bool
    created_at: datetime | None
    attachments: list[uuid.UUID]


def _val(x: Any) -> Any:
    return getattr(x, "value", x)


def _conv(c: Any) -> ConvView:
    return ConvView(id=c.id, title=getattr(c, "title", "") or "", model_id=getattr(c, "model_id", None),
                    system_prompt=getattr(c, "system_prompt", None))


def _msg(m: Any) -> MsgView:
    return MsgView(id=m.id, conversation_id=m.conversation_id, role=str(_val(m.role)), content=m.content or "",
                   status=str(_val(getattr(m, "status", "complete"))), parent_id=getattr(m, "parent_id", None),
                   model_name=getattr(m, "model_name", None), provider_kind=getattr(m, "provider_kind", None),
                   simulated=bool(getattr(m, "simulated", False)), created_at=getattr(m, "created_at", None),
                   attachments=list(getattr(m, "attachments", None) or []))


def get_conversation(db: Session, ctx: AuthContext, conversation_id: uuid.UUID) -> ConvView:
    """Ownership/tenant enforced by conversations.service.get_owned (raises NotFound)."""
    return _conv(_require("conversations").get_owned(db, ctx, conversation_id))


def create_conversation(db: Session, ctx: AuthContext, *, model_id: uuid.UUID | None) -> ConvView:
    return _conv(_require("conversations").create(db, ctx, model_id=model_id))


def add_message(db: Session, ctx: AuthContext, conversation_id: uuid.UUID, role: str, content: str,
                **meta: Any) -> uuid.UUID:
    return _require("conversations").add_message(db, ctx, conversation_id, role, content, **meta).id


def update_message(db: Session, ctx: AuthContext, message_id: uuid.UUID, **fields: Any) -> None:
    _require("conversations").update_message(db, ctx, message_id, **fields)


def get_message(db: Session, ctx: AuthContext, message_id: uuid.UUID) -> MsgView:
    svc = _require("conversations")
    fn = getattr(svc, "get_message", None)
    if fn is None:
        raise Unavailable("conversations.service.get_message is not available")
    return _msg(fn(db, ctx, message_id))


def list_messages(db: Session, ctx: AuthContext, conversation_id: uuid.UUID) -> list[MsgView]:
    """All messages of an owned conversation, oldest first."""
    svc = _require("conversations")
    fn = getattr(svc, "list_messages", None)
    if fn is None:
        raise Unavailable("conversations.service.list_messages is not available")
    out: list[MsgView] = []
    cursor: str | None = None
    while True:
        page = fn(db, ctx, conversation_id, limit=200, cursor=cursor)
        out += [_msg(m) for m in page.items]
        cursor = page.next_cursor
        if not cursor:
            return out


# ---- gateway ---------------------------------------------------------------------------------------------------
def open_stream(db: Session, ctx: AuthContext, messages: list[Any], **kw: Any) -> Any:
    """gateway_routing.stream(...) -> RoutedStream (.decision, iterable of chunks, .result, .close())."""
    gw = _require("gateway_routing")
    fn = getattr(gw, "stream", None)
    if fn is None:  # real module defines it in gateway_routing.invoke
        from aurora.gateway_routing import invoke
        fn = invoke.stream
    return fn(db, ctx, messages, **kw)


# ---- security / budgets / memory / uploads / audit / metrics ----------------------------------------------------
def assert_not_stopped(db: Session, ctx: AuthContext) -> None:
    mod = _svc("security")
    if mod is not None:
        mod.assert_not_stopped(db, ctx, _STOP_GENERATION)


def require_allowed(db: Session, ctx: AuthContext, action: str) -> None:
    """Policy gate (raises on deny / approval required). No-op only when the security module is not installed."""
    mod = _svc("security")
    if mod is not None:
        mod.require_allowed(db, ctx, action)


def scan_text(db: Session, ctx: AuthContext, text: str, source: str) -> Any | None:
    """Returns a ScanOut-like object or None when the security module is not installed."""
    mod = _svc("security")
    return mod.scan_text(db, ctx, text, source) if mod is not None else None


def budget_check(db: Session, ctx: AuthContext, *, tokens: int, conversation_id: uuid.UUID | None) -> None:
    mod = _svc("budgets")
    if mod is not None:
        mod.check(db, ctx, tokens=tokens, conversation_id=conversation_id)


def memory_search(db: Session, ctx: AuthContext, query: str, k: int) -> list[Any] | None:
    """SearchHitOut list, or None when memory is not installed."""
    mod = _svc("memory")
    if mod is None:
        return None
    from aurora.contracts.memory import SearchIn
    return list(mod.search(db, ctx, SearchIn(query=query[:2000], k=k)))


def read_upload_text(db: Session, ctx: AuthContext, upload_id: uuid.UUID, max_chars: int) -> str:
    return _require("uploads").read_text(db, ctx, upload_id, max_chars)


def audit(db: Session, ctx: AuthContext, action: str, *, resource_type: str, resource_id: uuid.UUID | None = None,
          outcome: str = "success", details: dict[str, Any] | None = None) -> None:
    mod = _svc("audit")
    if mod is not None:
        mod.record(db, ctx, action, resource_type=resource_type,
                   resource_id=str(resource_id) if resource_id else None, outcome=outcome, details=details)


def metric_inc(name: str, **labels: str) -> None:
    try:
        from aurora.observability import metrics
        metrics.inc(name, 1.0, **labels)
    except Exception:  # metrics must never break chat
        log.debug("metric %s not recorded", name, exc_info=True)
