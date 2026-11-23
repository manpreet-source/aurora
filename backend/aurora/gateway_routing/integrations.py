"""Optional, lazily-resolved wiring to lower-layer modules (providers, security, budgets, audit).

Modules that are not installed are reported (logged once) and skipped; any other import error propagates.
Tests replace the provider backend with `set_provider_backend`.
"""

from __future__ import annotations

import importlib
import logging
import uuid
from types import ModuleType
from typing import Any, Protocol

from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import ProviderAdapter, ProviderOut

log = logging.getLogger("aurora.gateway_routing")
_missing_logged: set[str] = set()


def optional_module(name: str) -> ModuleType | None:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        if exc.name and (name == exc.name or name.startswith(exc.name + ".")):
            if name not in _missing_logged:
                _missing_logged.add(name)
                log.warning("optional module %s not installed; related checks are skipped", name)
            return None
        raise


# ---- providers ---------------------------------------------------------------------------------------------
class ProviderBackend(Protocol):
    def ensure_defaults(self, db: Session, tenant_id: uuid.UUID) -> None: ...
    def list_providers(self, db: Session, ctx: AuthContext) -> list[ProviderOut]: ...
    def get_adapter(self, db: Session, provider_id: uuid.UUID, tenant_id: uuid.UUID) -> ProviderAdapter: ...


class _DefaultBackend:
    """Delegates to aurora.gateway_providers.service (get_adapter / list_providers / ensure_defaults)."""

    def _svc(self) -> Any:
        from aurora.errors import Unavailable
        mod = optional_module("aurora.gateway_providers.service")
        if mod is None:
            raise Unavailable("Provider module (gateway_providers) is not available")
        return mod

    def ensure_defaults(self, db: Session, tenant_id: uuid.UUID) -> None:
        self._svc().ensure_defaults(db, tenant_id)

    def list_providers(self, db: Session, ctx: AuthContext) -> list[ProviderOut]:
        return list(self._svc().list_providers(db, ctx))

    def get_adapter(self, db: Session, provider_id: uuid.UUID, tenant_id: uuid.UUID) -> ProviderAdapter:
        return self._svc().get_adapter(db, provider_id, tenant_id=tenant_id)


_backend: ProviderBackend = _DefaultBackend()


def set_provider_backend(backend: ProviderBackend | None) -> None:
    """Replace the provider backend (tests). None restores the default."""
    global _backend
    _backend = backend or _DefaultBackend()


def providers() -> ProviderBackend:
    return _backend


# ---- security / budgets / audit ----------------------------------------------------------------------------
def assert_not_stopped(db: Session, ctx: AuthContext) -> None:
    mod = optional_module("aurora.security.service")
    if mod is not None:
        from aurora.contracts.security import StopScope

        mod.assert_not_stopped(db, ctx, StopScope.generation)


def require_allowed(db: Session, ctx: AuthContext, action: str, resource: str | None = None) -> None:
    mod = optional_module("aurora.security.service")
    if mod is not None:
        mod.require_allowed(db, ctx, action, resource=resource)


def budget_check(db: Session, ctx: AuthContext, *, tokens: int, task_id: uuid.UUID | None,
                 conversation_id: uuid.UUID | None) -> None:
    mod = optional_module("aurora.budgets.service")
    if mod is not None:
        mod.check(db, ctx, tokens=tokens, task_id=task_id, conversation_id=conversation_id)


def budget_record(db: Session, ctx: AuthContext, *, tokens: int, cost_usd: float, seconds: float,
                  task_id: uuid.UUID | None, conversation_id: uuid.UUID | None) -> None:
    mod = optional_module("aurora.budgets.service")
    if mod is not None:
        mod.record_usage(db, ctx, tokens=tokens, cost_usd=cost_usd, seconds=seconds, task_id=task_id,
                         conversation_id=conversation_id)


def audit(db: Session, ctx: AuthContext, action: str, *, resource_type: str, resource_id: uuid.UUID | None = None,
          outcome: str = "success", details: dict[str, Any] | None = None) -> None:
    mod = optional_module("aurora.audit.service")
    if mod is not None:
        mod.record(db, ctx, action, resource_type=resource_type,
                   resource_id=str(resource_id) if resource_id else None, outcome=outcome, details=details)
