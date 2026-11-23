"""Tiny in-process registries that decouple modules (no cross-module imports needed).

Four seams, all process-global and thread-safe:
  * overview contributors  (system overview sections)
  * services               (one object per well-known name implementing a contracts.protocols Protocol)
  * plugins                (many objects per kind: trainers, benchmark suites, research sources, sim domains, ...)
  * events                 (fire-and-forget in-process pub/sub; handlers must never raise into the producer)
Providers register in their module's `hooks.install(app)` (or at import); consumers look up lazily at call time and
MUST handle "not registered" (module absent) honestly (report unavailable), never assume presence.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from .contracts.common import AuthContext

log = logging.getLogger("aurora.registry")
_lock = threading.RLock()

# system.overview calls each contributor; a module registers in its hooks.install(app) or at import.
OverviewContributor = Callable[[Session, AuthContext], dict[str, Any]]
_overview: dict[str, OverviewContributor] = {}


def register_overview_contributor(section: str, fn: OverviewContributor) -> None:
    """section must be a key of contracts.system.OverviewState (e.g. 'tasks', 'memory', 'agents')."""
    _overview[section] = fn


def overview_contributors() -> dict[str, OverviewContributor]:
    return dict(_overview)


# ---- services (single provider per name; names listed in contracts.protocols.SERVICE_NAMES) -------------------
_services: dict[str, Any] = {}


def register_service(name: str, impl: Any) -> None:
    with _lock:
        _services[name] = impl


def get_service(name: str) -> Any | None:
    """Return the registered implementation or None (module absent / not started). Callers must degrade honestly."""
    with _lock:
        return _services.get(name)


def unregister_service(name: str) -> None:
    with _lock:
        _services.pop(name, None)


# ---- plugins (many per kind; kinds listed in contracts.protocols.PLUGIN_KINDS) -------------------------------
_plugins: dict[str, dict[str, Any]] = {}


def register_plugin(kind: str, name: str, impl: Any) -> None:
    with _lock:
        _plugins.setdefault(kind, {})[name] = impl


def get_plugin(kind: str, name: str) -> Any | None:
    with _lock:
        return _plugins.get(kind, {}).get(name)


def list_plugins(kind: str) -> dict[str, Any]:
    with _lock:
        return dict(_plugins.get(kind, {}))


def unregister_plugin(kind: str, name: str) -> None:
    with _lock:
        _plugins.get(kind, {}).pop(name, None)


# ---- events ---------------------------------------------------------------------------------------------------
EventHandler = Callable[[str, dict[str, Any]], None]
_handlers: dict[str, list[EventHandler]] = {}


def subscribe(event: str, handler: EventHandler) -> None:
    """event is an exact name or a prefix ending in '.*' (e.g. 'task.*')."""
    with _lock:
        hs = _handlers.setdefault(event, [])
        if handler not in hs:  # idempotent: create_app() runs hooks.install again for every app instance
            hs.append(handler)


def emit(event: str, payload: dict[str, Any]) -> None:
    """Deliver to matching handlers. Payload must contain `tenant_id` (str) and no secrets. Never raises."""
    with _lock:
        matched = [h for pat, hs in _handlers.items() for h in hs
                   if pat == event or (pat.endswith(".*") and event.startswith(pat[:-1]))]
    for h in matched:
        try:
            h(event, payload)
        except Exception:  # noqa: BLE001 - a subscriber must never break the producer
            log.exception("event handler failed for %s", event)


def clear_registries() -> None:  # tests (overview contributors only, as in Phase 1)
    _overview.clear()


def clear_all_registries() -> None:  # tests that need a pristine process-global state
    with _lock:
        _overview.clear()
        _services.clear()
        _plugins.clear()
        _handlers.clear()
