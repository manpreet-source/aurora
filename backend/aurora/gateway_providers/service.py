"""Provider CRUD, adapter construction, health tests. All DB access for gateway_providers lives here."""

from __future__ import annotations

import importlib
import logging
import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from aurora.clock import utcnow
from aurora.contracts.common import AuthContext
from aurora.contracts.gateway import (
    LOCAL_FALLBACK_LABEL,
    ProviderAdapter,
    ProviderCreate,
    ProviderKind,
    ProviderOut,
    ProviderStatus,
    ProviderTestOut,
    ProviderUpdate,
)
from aurora.errors import BadRequest, Conflict, NotFound, Unavailable

from . import vault
from .adapters import (
    ISOLATION_WARNING,
    AnthropicAdapter,
    LocalFallbackAdapter,
    OpenAICompatibleAdapter,
    VllmAdapter,
)
from .models import ProviderRow

log = logging.getLogger("aurora.gateway_providers")

FALLBACK_NAME = "local-fallback"
ALLOWED_CONFIG = {"timeout_seconds", "anthropic_version", "flavor", "max_tokens_param"}
FLAVORS = {"openai", "vllm", "ollama", "lmstudio", "llamacpp", "other"}
_SECRETISH = ("key", "token", "secret", "password", "authorization")


# ---- optional cross-module wiring (audit/security are other layers; lazy so this module stays importable) ----
def _lazy(module: str) -> Any | None:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if exc.name == module:
            return None
        raise


def audit(db: Session, ctx: AuthContext, action: str, row: ProviderRow | None, *, outcome: str = "success",
          details: dict[str, Any] | None = None) -> None:
    mod = _lazy("aurora.audit.service")
    if mod is None:
        log.warning("audit module unavailable; %s not recorded", action)
        return
    mod.record(db, ctx, action, resource_type="provider", resource_id=str(row.id) if row else None,
               outcome=outcome, details=details or {})


def _require_allowed(db: Session, ctx: AuthContext, action: str, row: ProviderRow) -> None:
    """Security gate for actions that contact an external host. Absent module => not enforced (logged)."""
    mod = _lazy("aurora.security.service")
    if mod is None:
        log.warning("security module unavailable; policy gate skipped for %s", action)
        return
    mod.assert_not_stopped(db, ctx)
    mod.require_allowed(db, ctx, action, resource=f"provider:{row.id}")


# ---- mapping --------------------------------------------------------------------------------------------
def to_out(row: ProviderRow) -> ProviderOut:
    return ProviderOut(
        id=row.id, name=row.name, kind=ProviderKind(row.kind), base_url=row.base_url,
        has_api_key=bool(row.api_key_encrypted), default_model=row.default_model, enabled=row.enabled,
        status=ProviderStatus(row.status), status_detail=row.status_detail,
        simulated=row.kind == ProviderKind.local_fallback, last_checked_at=row.last_checked_at,
        config=dict(row.config or {}))


def validate_config(config: dict[str, Any]) -> dict[str, Any]:
    for k, v in config.items():
        if any(s in k.lower() for s in _SECRETISH):
            raise BadRequest(f"config key {k!r} looks like a secret; use api_key")
        if k not in ALLOWED_CONFIG:
            raise BadRequest(f"unknown config key {k!r}", details={"allowed": sorted(ALLOWED_CONFIG)})
        if k == "timeout_seconds" and (isinstance(v, bool) or not isinstance(v, int | float) or not 1 <= v <= 600):
            raise BadRequest("config.timeout_seconds must be a number between 1 and 600")
        if k == "flavor" and v not in FLAVORS:
            raise BadRequest("config.flavor invalid", details={"allowed": sorted(FLAVORS)})
        if k == "max_tokens_param" and v not in ("max_tokens", "max_completion_tokens"):
            raise BadRequest("config.max_tokens_param must be max_tokens or max_completion_tokens")
    return dict(config)


def _initial_status(kind: ProviderKind, base_url: str | None, has_key: bool) -> tuple[ProviderStatus, str]:
    if kind == ProviderKind.openai_compatible and not base_url:
        return ProviderStatus.unconfigured, "base_url is required"
    if kind == ProviderKind.anthropic and not has_key and not base_url:
        return ProviderStatus.unconfigured, "API key is required"
    return ProviderStatus.unconfigured, "not tested yet"


# ---- queries --------------------------------------------------------------------------------------------
def _get_row(db: Session, tenant_id: uuid.UUID, provider_id: uuid.UUID) -> ProviderRow:
    row = db.execute(select(ProviderRow).where(ProviderRow.tenant_id == tenant_id,
                                               ProviderRow.id == provider_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Provider not found")
    return row


def ensure_defaults(db: Session, tenant_id: uuid.UUID) -> None:
    """Seed the deterministic fallback provider for the tenant (idempotent, race-safe)."""
    exists = db.execute(select(ProviderRow.id).where(
        ProviderRow.tenant_id == tenant_id, ProviderRow.kind == ProviderKind.local_fallback.value)).first()
    if exists:
        return
    try:
        with db.begin_nested():
            db.add(ProviderRow(
                tenant_id=tenant_id, name=FALLBACK_NAME, kind=ProviderKind.local_fallback.value, enabled=True,
                status=ProviderStatus.healthy.value, status_detail=f"{LOCAL_FALLBACK_LABEL}; offline",
                default_model="local-fallback-v1", last_checked_at=utcnow(), config={}))
            db.flush()
    except IntegrityError:
        log.debug("fallback provider seeded concurrently for tenant %s", tenant_id)


def list_providers(db: Session, ctx: AuthContext) -> list[ProviderOut]:
    ensure_defaults(db, ctx.tenant_id)
    rows = db.execute(select(ProviderRow).where(ProviderRow.tenant_id == ctx.tenant_id)
                      .order_by(ProviderRow.created_at, ProviderRow.id)).scalars().all()
    return [to_out(r) for r in rows]


def list_enabled(db: Session, tenant_id: uuid.UUID | None = None) -> list[ProviderOut]:
    """Enabled providers of the session's tenant (or explicit tenant_id for un-tenanted sessions)."""
    tid = tenant_id or db.info.get("tenant_id")
    if tid is None:
        raise BadRequest("list_enabled needs a tenant-bound session or tenant_id")
    ensure_defaults(db, tid)
    rows = db.execute(select(ProviderRow).where(ProviderRow.tenant_id == tid, ProviderRow.enabled.is_(True))
                      .order_by(ProviderRow.created_at, ProviderRow.id)).scalars().all()
    return [to_out(r) for r in rows]


def get_provider(db: Session, ctx: AuthContext, provider_id: uuid.UUID) -> ProviderOut:
    ensure_defaults(db, ctx.tenant_id)
    return to_out(_get_row(db, ctx.tenant_id, provider_id))


# ---- mutations ------------------------------------------------------------------------------------------
def create_provider(db: Session, ctx: AuthContext, body: ProviderCreate) -> ProviderOut:
    ensure_defaults(db, ctx.tenant_id)
    if body.kind == ProviderKind.local_fallback:
        raise Conflict("The local fallback provider is seeded automatically and cannot be created")
    if body.kind == ProviderKind.openai_compatible and not body.base_url:
        raise BadRequest("base_url is required for openai_compatible providers")
    mod = _lazy("aurora.security.service")
    if mod is not None:
        mod.assert_not_stopped(db, ctx)
        mod.require_allowed(db, ctx, "provider.create", resource=f"provider:{body.name}")
    base_url = vault.validate_base_url(body.base_url) if body.base_url else None
    config = validate_config(body.config)
    dup = db.execute(select(ProviderRow.id).where(ProviderRow.tenant_id == ctx.tenant_id,
                                                  ProviderRow.name == body.name)).first()
    if dup:
        raise Conflict("A provider with this name already exists")
    status, detail = _initial_status(body.kind, base_url, bool(body.api_key))
    if config.get("flavor") == "vllm":
        detail = f"{detail}. {ISOLATION_WARNING}"
    row = ProviderRow(
        tenant_id=ctx.tenant_id, name=body.name, kind=body.kind.value, base_url=base_url,
        api_key_encrypted=vault.encrypt_secret(body.api_key) if body.api_key else None,
        default_model=body.default_model, enabled=True, status=status.value, status_detail=detail, config=config)
    db.add(row)
    db.flush()
    audit(db, ctx, "provider.create", row, details={"name": row.name, "kind": row.kind,
                                                    "has_api_key": bool(row.api_key_encrypted)})
    return to_out(row)


def update_provider(db: Session, ctx: AuthContext, provider_id: uuid.UUID, body: ProviderUpdate) -> ProviderOut:
    ensure_defaults(db, ctx.tenant_id)
    row = _get_row(db, ctx.tenant_id, provider_id)
    _require_allowed(db, ctx, "provider.update", row)
    fields = body.model_dump(exclude_unset=True)
    is_fallback = row.kind == ProviderKind.local_fallback.value
    if is_fallback and {"base_url", "api_key", "default_model", "config"} & fields.keys():
        raise BadRequest("The local fallback provider only supports changing name and enabled")
    changed: list[str] = []
    connection_changed = False
    if body.name is not None and body.name != row.name:
        if not body.name:
            raise BadRequest("name must not be empty")
        if db.execute(select(ProviderRow.id).where(ProviderRow.tenant_id == ctx.tenant_id,
                                                   ProviderRow.name == body.name,
                                                   ProviderRow.id != row.id)).first():
            raise Conflict("A provider with this name already exists")
        row.name = body.name
        changed.append("name")
    if "base_url" in fields:
        if body.base_url:
            row.base_url = vault.validate_base_url(body.base_url)
        elif row.kind == ProviderKind.openai_compatible.value:
            raise BadRequest("base_url is required for openai_compatible providers")
        else:
            row.base_url = None
        changed.append("base_url")
        connection_changed = True
    if "base_url" in fields and "api_key" not in fields and row.api_key_encrypted:
        row.api_key_encrypted = None  # a stored key must never be forwarded to a new host
        changed.append("api_key_cleared")
    if "api_key" in fields:  # empty string clears the key
        row.api_key_encrypted = vault.encrypt_secret(body.api_key) if body.api_key else None
        changed.append("api_key")
        connection_changed = True
    if "default_model" in fields:
        row.default_model = body.default_model or None
        changed.append("default_model")
    if body.enabled is not None and body.enabled != row.enabled:
        row.enabled = body.enabled
        changed.append("enabled")
    if body.config is not None:
        row.config = validate_config(body.config)
        changed.append("config")
        connection_changed = True
    if connection_changed:
        note = "connection settings changed; not tested yet"
        if (row.config or {}).get("flavor") == "vllm":
            note = f"{note}. {ISOLATION_WARNING}"
        row.status, row.status_detail, row.last_checked_at = ProviderStatus.unconfigured.value, note, None
    db.flush()
    audit(db, ctx, "provider.update", row, details={"fields": changed})
    return to_out(row)


def delete_provider(db: Session, ctx: AuthContext, provider_id: uuid.UUID) -> None:
    row = _get_row(db, ctx.tenant_id, provider_id)
    if row.kind == ProviderKind.local_fallback.value:
        raise Conflict("The local fallback provider cannot be deleted (it can be disabled)")
    removed: dict[str, int] = {}
    try:
        routing = importlib.import_module("aurora.gateway_routing.service")
    except ImportError:
        log.warning("gateway_routing unavailable; dependent models of provider %s not cleaned", provider_id)
    else:
        removed = routing.purge_provider(db, ctx.tenant_id, row.id)
    audit(db, ctx, "provider.delete", row, details={"name": row.name, "kind": row.kind, "removed": removed})
    db.delete(row)
    db.flush()


# ---- adapters / health ----------------------------------------------------------------------------------
def build_adapter(row: ProviderRow) -> ProviderAdapter:
    key = vault.decrypt_secret(row.api_key_encrypted) if row.api_key_encrypted else None
    kind = ProviderKind(row.kind)
    if kind == ProviderKind.local_fallback:
        return LocalFallbackAdapter()
    if kind == ProviderKind.anthropic:
        return AnthropicAdapter(row.base_url, key, config=row.config)
    if not row.base_url:
        raise Unavailable("Provider has no base_url configured")
    if (row.config or {}).get("flavor") == "vllm":
        return VllmAdapter(row.base_url, key, config=row.config)
    return OpenAICompatibleAdapter(row.base_url, key, config=row.config)


def get_adapter(db: Session, provider_id: uuid.UUID, *, tenant_id: uuid.UUID | None = None) -> ProviderAdapter:
    """Adapter for an enabled provider of the caller's tenant (session tenant or explicit tenant_id)."""
    tid = tenant_id or db.info.get("tenant_id")
    if tid is None:
        raise BadRequest("get_adapter needs a tenant-bound session or tenant_id")
    row = _get_row(db, tid, provider_id)
    if not row.enabled:
        raise Unavailable("Provider is disabled")
    return build_adapter(row)


def test_provider(db: Session, ctx: AuthContext, provider_id: uuid.UUID) -> ProviderTestOut:
    """Live connectivity test; persists the observed status. Contacts the provider's host (policy-gated)."""
    ensure_defaults(db, ctx.tenant_id)
    row = _get_row(db, ctx.tenant_id, provider_id)
    _require_allowed(db, ctx, "provider.test", row)
    adapter = build_adapter(row)
    started = time.monotonic()
    status, detail = adapter.health()
    latency = (time.monotonic() - started) * 1000
    found = getattr(adapter, "last_models_found", None)
    if row.kind == ProviderKind.local_fallback.value:
        found = len(adapter.list_models())
    row.status, row.status_detail, row.last_checked_at = status.value, detail[:500], utcnow()
    db.flush()
    ok = status in (ProviderStatus.healthy, ProviderStatus.degraded)
    audit(db, ctx, "provider.test", row, outcome="success" if ok else "failure",
          details={"status": status.value, "latency_ms": round(latency, 1)})
    return ProviderTestOut(ok=ok, status=status, detail=detail, latency_ms=round(latency, 1),
                           models_found=found)
