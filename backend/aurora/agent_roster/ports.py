"""Lazy, honest access to other modules. Nothing here is imported at module load; every accessor returns None (or raises
Unavailable) when the capability is absent, and callers say so. Cross-module calls go through `aurora.registry`
services/plugins wherever a Protocol exists; the remaining probes are for modules whose service API is not part of
the Protocol table (agent_registry, agent_messages, collab)."""

from __future__ import annotations

import contextlib
import importlib
import inspect
import uuid
from collections.abc import Callable
from types import ModuleType
from typing import Any

from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from ..contracts.protocols import (
    PLUGIN_RESEARCH_SOURCE,
    PLUGIN_SIM_DOMAIN,
    SERVICE_ACTIVE_CONFIG,
    SERVICE_SANDBOX,
    SERVICE_SIMULATION,
    SERVICE_TOOL_GATEWAY,
)
from ..errors import AppError, Unavailable


def _module(name: str) -> ModuleType | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _flex(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Call fn with only the keyword arguments its signature accepts (tolerates additive differences)."""
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(*args, **kwargs)
    return fn(*args, **{k: v for k, v in kwargs.items() if k in params})


def _first(mod: ModuleType | None, names: tuple[str, ...]) -> Callable[..., Any] | None:
    if mod is None:
        return None
    for n in names:
        fn = getattr(mod, n, None)
        if callable(fn):
            return fn
    return None


# ---- registry services / plugins (Protocols) ---------------------------------------------------------------
def tool_gateway() -> Any | None:
    return registry.get_service(SERVICE_TOOL_GATEWAY)


def sandbox() -> Any | None:
    return registry.get_service(SERVICE_SANDBOX)


def simulation_engine() -> Any | None:
    return registry.get_service(SERVICE_SIMULATION)


def research_sources() -> dict[str, Any]:
    return registry.list_plugins(PLUGIN_RESEARCH_SOURCE)


def sim_domains() -> dict[str, Any]:
    return registry.list_plugins(PLUGIN_SIM_DOMAIN)


def active_prompt(db: Session, tenant_id: uuid.UUID, key: str) -> str | None:
    """System prompt from an approved staged release (evo_release), if any. Never raises."""
    reader = registry.get_service(SERVICE_ACTIVE_CONFIG)
    if reader is None:
        return None
    try:
        from ..contracts.evo_release import ConfigTarget

        v = reader.get(db, tenant_id, ConfigTarget.agent_prompt, f"agent:{key}.system_prompt")
    except Exception:  # noqa: BLE001 - a broken config reader must not take agents down
        return None
    if not v:
        return None
    text = v.get("system_prompt") or v.get("value") or v.get("prompt")
    return text if isinstance(text, str) and text.strip() else None


def documents_service() -> Any | None:
    mod = _module("aurora.documents.service")
    return mod if mod is not None and hasattr(mod, "search") else None


# ---- agent_registry (definitions) -------------------------------------------------------------------------------
_registry_override: Any | None = None


def set_registry_adapter(adapter: Any | None) -> None:
    """Tests only: an object with get(db, ctx, key) / create(db, ctx, payload, builtin=True)."""
    global _registry_override
    _registry_override = adapter


def registry_available() -> bool:
    return _registry_override is not None or _module("aurora.agent_registry.service") is not None


def get_definition(db: Session, ctx: AuthContext, key: str) -> Any | None:
    if _registry_override is not None:
        return _registry_override.get(db, ctx, key)
    mod = _module("aurora.agent_registry.service")
    if mod is None:
        raise Unavailable("agent_registry module is not loaded")
    fn = _first(mod, ("get_by_key",))
    if fn is None:
        raise Unavailable("agent_registry.service exposes no get_by_key")
    return fn(db, ctx.tenant_id, key)


def create_definition(db: Session, ctx: AuthContext, payload: Any) -> Any:
    if _registry_override is not None:
        return _registry_override.create(db, ctx, payload, builtin=True)
    mod = _module("aurora.agent_registry.service")
    if mod is None:
        raise Unavailable("agent_registry module is not loaded")
    fn = _first(mod, ("create_agent", "create"))
    if fn is None:
        raise Unavailable("agent_registry.service exposes no create function")
    return _flex(fn, db, ctx, payload, builtin=True)


# ---- agent_messages (runs; limits + counters live there) ---------------------------------------------------------
def _messages() -> Any | None:
    return _module("aurora.agent_messages.service")


def create_run(db: Session, ctx: AuthContext, goal: str, entry_agent: str, simulated: bool = False) -> uuid.UUID | None:
    """New single-agent run, or None when run tracking is unavailable (agent_messages absent / no agent directory)."""
    mod = _messages()
    if mod is None or not hasattr(mod, "create_run"):
        return None
    try:
        return mod.create_run(db, ctx, goal=goal, entry_agent=entry_agent, simulated=simulated).id
    except (Unavailable, AppError):
        return None


def record_step(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> bool:
    """Count a step against the run's limits (raises RunLimitExceeded / RunNotActive / NotFound). False = no tracking."""
    mod = _messages()
    if mod is None or not hasattr(mod, "record_step"):
        return False
    mod.record_step(db, ctx, run_id)
    return True


def record_tool_call(db: Session, ctx: AuthContext, run_id: uuid.UUID) -> None:
    mod = _messages()
    if mod is not None and hasattr(mod, "record_tool_call"):
        mod.record_tool_call(db, ctx, run_id)


def finish_run(db: Session, ctx: AuthContext, run_id: uuid.UUID, status: str, error: str | None,
               simulated: bool = False) -> None:
    mod = _messages()
    if mod is None or not hasattr(mod, "finish_run"):
        return
    from ..contracts.agent_messages import RunStatus

    st = {"succeeded": RunStatus.succeeded, "limit_exceeded": RunStatus.limit_exceeded}.get(status, RunStatus.failed)
    with contextlib.suppress(AppError):  # already terminal (e.g. limit_exceeded recorded by agent_messages)
        _flex(mod.finish_run, db, ctx, run_id, st, error=error, simulated=simulated)


# ---- collab (human review queue) ---------------------------------------------------------------------------------
def enqueue_review(db: Session, ctx: AuthContext, **kw: Any) -> Any | None:
    """Returns the review item, or None when collab is absent (caller reports review as unavailable)."""
    fn = _first(_module("aurora.collab.service"), ("enqueue_review",))
    if fn is None:
        return None
    return _flex(fn, db, ctx, **kw)


def enable_definition(db: Session, ctx: AuthContext, definition: Any) -> Any | None:
    """Best-effort enable of a freshly seeded definition; None when the registry offers no such function."""
    if _registry_override is not None:
        fn = getattr(_registry_override, "enable", None)
        return fn(db, ctx, definition) if fn else None
    fn = _first(_module("aurora.agent_registry.service"), ("enable_agent", "enable"))
    if fn is None:
        return None
    return _flex(fn, db, ctx, getattr(definition, "id", definition))


def delegate(db: Session, ctx: AuthContext, run_id: uuid.UUID, sender: str, recipient: str, content: str) -> None:
    """Record a delegation through agent_messages (edge, depth, cycle/scope/limit checks). Raises on rejection."""
    mod = _messages()
    if mod is None or not hasattr(mod, "send"):
        return
    from ..contracts.agent_messages import AgentMessage, MessageType

    mod.send(db, ctx, AgentMessage(run_id=run_id, type=MessageType.delegate, sender=sender, recipient=recipient,
                                   content=content[:2000]))
