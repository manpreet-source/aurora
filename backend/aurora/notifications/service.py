"""notifications service: fan-out to recipients (preferences), inbox, webhooks, audit tail. All DB access lives here."""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import JSON, Boolean, Uuid, column, func, inspect, select, table, update
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..audit.models import AuditEvent
from ..clock import utcnow
from ..config import Settings
from ..contracts.common import AuthContext
from ..contracts.notifications import (
    ChannelPref,
    NotificationEnvelope,
    NotificationKind,
    NotificationOut,
    PreferencesIn,
    PreferencesOut,
    Severity,
    UnreadCountOut,
    WebhookCreate,
    WebhookOut,
    WebhookTestOut,
)
from ..contracts.rbac import permissions_for_roles
from ..errors import BadRequest, Conflict, NotFound, ValidationFailed
from ..pagination import paginate
from . import mapping, webhooks
from .models import NotificationCursor, NotificationPreference, NotificationRow, NotificationWebhook

log = logging.getLogger("aurora.notifications")
_SEV_ORDER = {"info": 0, "warning": 1, "critical": 2}
_KINDS = {k.value for k in NotificationKind}
MAX_WEBHOOKS = 20
BACKFILL = timedelta(days=7)
_users = table("core_auth_user", column("id", Uuid(as_uuid=True)), column("tenant_id", Uuid(as_uuid=True)),
               column("roles", JSON), column("is_active", Boolean))


# ---------------------------------------------------------------- recipients / preferences
def _recipients(db: Session, tenant_id: uuid.UUID, env: NotificationEnvelope) -> list[uuid.UUID]:
    if env.user_id is not None:
        return [env.user_id]
    if not inspect(db.connection()).has_table("core_auth_user"):
        return []
    perm = mapping.KIND_PERMISSION.get(env.kind)
    out: list[uuid.UUID] = []
    for uid, roles in db.execute(select(_users.c.id, _users.c.roles).where(
            _users.c.tenant_id == tenant_id, _users.c.is_active.is_(True))).all():
        if perm is None or "*" in (perms := permissions_for_roles(list(roles or []))) or perm in perms:
            out.append(uid)
    return out


def _prefs(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, NotificationPreference]:
    rows = db.execute(select(NotificationPreference).where(NotificationPreference.tenant_id == tenant_id,
                                                           NotificationPreference.user_id.in_(user_ids))).scalars()
    return {r.user_id: r for r in rows}


def _channel(pref: NotificationPreference | None, kind: str) -> ChannelPref:
    raw = (pref.channels if pref else {}).get(kind)
    return ChannelPref(**raw) if isinstance(raw, dict) else ChannelPref()


def _wants(pref: NotificationPreference | None, kind: str, severity: str) -> bool:
    """Critical notifications bypass the severity floor and per-kind in-app opt-out."""
    if severity == "critical":
        return True
    floor = pref.min_severity if pref else "info"
    return _SEV_ORDER[severity] >= _SEV_ORDER.get(floor, 0)


# ---------------------------------------------------------------- notify (NotificationSink)
def notify(db: Session, tenant_id: uuid.UUID, env: NotificationEnvelope, *, settings: Settings | None = None) -> int:
    """Create inbox rows for recipients (+ webhook deliveries). Caller commits. Returns inbox rows created."""
    users = _recipients(db, tenant_id, env)
    if not users:
        return 0
    prefs = _prefs(db, tenant_id, users)
    created, want_webhook = 0, False
    for uid in users:
        pref = prefs.get(uid)
        if not _wants(pref, env.kind.value, env.severity.value):
            continue
        ch = _channel(pref, env.kind.value)
        want_webhook = want_webhook or ch.webhook
        if not ch.in_app and env.severity != Severity.critical:
            continue
        key = f"{uid}:{env.kind.value}:{env.source_ref}" if env.source_ref else None
        if key and db.execute(select(NotificationRow.id).where(NotificationRow.tenant_id == tenant_id,
                                                               NotificationRow.dedupe_key == key)).first():
            continue
        # Duplicate check above; a concurrent duplicate hits uq_notifications_item_dedupe at flush, which fails the
        # caller's commit (the audit tail retries on the next read; event handlers log and drop).
        db.add(NotificationRow(tenant_id=tenant_id, user_id=uid, kind=env.kind.value, severity=env.severity.value,
                               title=env.title[:300], body=env.body, link=env.link, source_module=env.source_module,
                               source_ref=env.source_ref, dedupe_key=key))
        db.flush()  # makes the row visible to the next duplicate check within this batch
        created += 1
    if want_webhook and settings is not None and env.kind.value != "password_reset":  # link carries a secret
        _fan_out_webhooks(db, tenant_id, env, settings)
    return created


def _payload(env: NotificationEnvelope, event_id: str) -> dict[str, Any]:
    return {"id": event_id, "kind": env.kind.value, "severity": env.severity.value, "title": env.title,
            "body": env.body, "link": env.link, "source_module": env.source_module, "source_ref": env.source_ref,
            "created_at": utcnow().isoformat()}


def _send(db: Session, settings: Settings, hook: NotificationWebhook, payload: dict[str, Any]) -> webhooks.Result:
    secret = webhooks.decrypt_secret(settings, hook.secret_enc)
    if secret is None:
        res = webhooks.Result("failed", None, "stored secret cannot be decrypted (encryption key changed?)")
    else:
        res = webhooks.deliver(settings, hook.url, secret, payload["id"], payload)
    hook.last_status, hook.last_attempt_at = res.status, utcnow()
    db.flush()
    return res


def _fan_out_webhooks(db: Session, tenant_id: uuid.UUID, env: NotificationEnvelope, settings: Settings) -> None:
    if env.kind.value == "password_reset":  # secrets-bearing kind: never leaves through webhooks
        return
    hooks = db.execute(select(NotificationWebhook).where(NotificationWebhook.tenant_id == tenant_id,
                                                         NotificationWebhook.enabled.is_(True))).scalars().all()
    payload = _payload(env, str(uuid.uuid4()))
    for h in hooks:
        if h.kinds and env.kind.value not in h.kinds:
            continue
        try:
            _send(db, settings, h, payload)
        except Exception:  # noqa: BLE001 - delivery is best effort
            log.exception("webhook delivery crashed")


class Sink:
    """NotificationSink provider (registry service `notification_sink`). Never raises into the producer."""

    def __init__(self, settings_fn: Any) -> None:
        self._settings = settings_fn

    def notify(self, db: Session, tenant_id: uuid.UUID, envelope: NotificationEnvelope) -> int:
        try:
            return notify(db, tenant_id, envelope, settings=self._settings())
        except Exception:  # noqa: BLE001
            log.exception("notify failed")
            return 0


# ---------------------------------------------------------------- audit tail
def sync_from_audit(db: Session, tenant_id: uuid.UUID, *, settings: Settings | None = None, batch: int = 500) -> int:
    """Turn new audit rows of Phase 1 modules into notifications. Idempotent (cursor + dedupe keys)."""
    cur = db.execute(select(NotificationCursor).where(NotificationCursor.tenant_id == tenant_id)).scalar_one_or_none()
    first = cur is None
    if cur is None:
        cur = NotificationCursor(tenant_id=tenant_id, last_seq=0)
        db.add(cur)
    q = select(AuditEvent).where(AuditEvent.tenant_id == tenant_id, AuditEvent.seq > cur.last_seq)
    if first:
        q = q.where(AuditEvent.ts >= utcnow() - BACKFILL)
    rows = db.execute(q.order_by(AuditEvent.seq).limit(batch)).scalars().all()
    made = 0
    for ev in rows:
        if ev.action not in mapping.AUDIT_ACTIONS:
            continue
        env = mapping.from_audit(ev.action, ev.outcome, ev.resource_id, ev.actor_id, ev.seq, ev.details or {})
        if env is not None:
            made += notify(db, tenant_id, env, settings=settings)
    if rows:
        cur.last_seq = rows[-1].seq
    db.flush()
    return made


# ---------------------------------------------------------------- inbox
def list_inbox(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, unread: bool | None,
               kind: str | None) -> tuple[list[NotificationOut], str | None]:
    if kind is not None and kind not in _KINDS:
        raise ValidationFailed("Unknown notification kind", details={"allowed": sorted(_KINDS)})
    stmt = select(NotificationRow).where(NotificationRow.user_id == ctx.user_id)
    if unread is True:
        stmt = stmt.where(NotificationRow.read_at.is_(None))
    elif unread is False:
        stmt = stmt.where(NotificationRow.read_at.is_not(None))
    if kind:
        stmt = stmt.where(NotificationRow.kind == kind)
    rows, nxt = paginate(db, stmt, NotificationRow, limit=limit, cursor=cursor)
    return [NotificationOut.model_validate(r) for r in rows], nxt


def unread_count(db: Session, ctx: AuthContext) -> UnreadCountOut:
    n = db.execute(select(func.count()).select_from(NotificationRow).where(
        NotificationRow.user_id == ctx.user_id, NotificationRow.read_at.is_(None))).scalar_one()
    return UnreadCountOut(unread=n)


def mark_read(db: Session, ctx: AuthContext, nid: uuid.UUID) -> NotificationOut:
    row = db.execute(select(NotificationRow).where(NotificationRow.id == nid,
                                                   NotificationRow.user_id == ctx.user_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Notification not found")
    if row.read_at is None:
        row.read_at = utcnow()
        audit.record(db, ctx, "notifications.read", resource_type="notification", resource_id=row.id)
    db.flush()
    return NotificationOut.model_validate(row)


def read_all(db: Session, ctx: AuthContext) -> int:
    res = db.execute(update(NotificationRow).where(
        NotificationRow.tenant_id == ctx.tenant_id, NotificationRow.user_id == ctx.user_id,
        NotificationRow.read_at.is_(None)).values(read_at=utcnow()))
    n = int(res.rowcount or 0)  # type: ignore[attr-defined]
    audit.record(db, ctx, "notifications.read_all", resource_type="notification", details={"count": n})
    return n


# ---------------------------------------------------------------- preferences
def _prefs_out(row: NotificationPreference | None) -> PreferencesOut:
    if row is None:
        return PreferencesOut(channels={})
    return PreferencesOut(channels={k: ChannelPref(**v) for k, v in row.channels.items()},
                          min_severity=Severity(row.min_severity))


def get_preferences(db: Session, ctx: AuthContext) -> PreferencesOut:
    row = db.execute(select(NotificationPreference).where(NotificationPreference.user_id == ctx.user_id)).scalar_one_or_none()
    return _prefs_out(row)


def put_preferences(db: Session, ctx: AuthContext, body: PreferencesIn) -> PreferencesOut:
    bad = sorted(set(body.channels) - _KINDS)
    if bad:
        raise ValidationFailed("Unknown notification kinds", details={"unknown": bad})
    row = db.execute(select(NotificationPreference).where(NotificationPreference.user_id == ctx.user_id)).scalar_one_or_none()
    if row is None:
        row = NotificationPreference(tenant_id=ctx.tenant_id, user_id=ctx.user_id)
        db.add(row)
    row.channels = {k: v.model_dump() for k, v in body.channels.items()}
    if body.min_severity is not None:
        row.min_severity = body.min_severity.value
    audit.record(db, ctx, "notifications.preferences.update", resource_type="notification_preferences",
                 resource_id=ctx.user_id)
    db.flush()
    return _prefs_out(row)


# ---------------------------------------------------------------- webhooks
def _hook_out(h: NotificationWebhook) -> WebhookOut:
    return WebhookOut(id=h.id, url=h.url, kinds=[NotificationKind(k) for k in h.kinds], enabled=h.enabled,
                      has_secret=bool(h.secret_enc), description=h.description, last_status=h.last_status or "never",
                      last_attempt_at=h.last_attempt_at, created_at=h.created_at)


def list_webhooks(db: Session, ctx: AuthContext) -> list[WebhookOut]:
    rows = db.execute(select(NotificationWebhook).where(NotificationWebhook.tenant_id == ctx.tenant_id)
                      .order_by(NotificationWebhook.created_at.desc())).scalars().all()
    return [_hook_out(r) for r in rows]


def create_webhook(db: Session, ctx: AuthContext, body: WebhookCreate, settings: Settings) -> WebhookOut:
    try:
        webhooks.parse_url(body.url, settings)
    except webhooks.Blocked as exc:
        audit.record(db, ctx, "notifications.webhook.create", resource_type="notification_webhook",
                     outcome="denied", details={"reason": str(exc)})
        db.commit()  # keep the denial audit
        raise BadRequest(f"Webhook URL rejected: {exc}", details={"reason": "ssrf_blocked"}) from exc
    n = db.execute(select(func.count()).select_from(NotificationWebhook).where(
        NotificationWebhook.tenant_id == ctx.tenant_id)).scalar_one()
    if n >= MAX_WEBHOOKS:
        raise Conflict(f"At most {MAX_WEBHOOKS} webhooks per tenant")
    h = NotificationWebhook(tenant_id=ctx.tenant_id, url=body.url, secret_enc=webhooks.encrypt_secret(settings, body.secret),
                            kinds=[k.value for k in body.kinds], description=body.description, created_by=ctx.user_id)
    db.add(h)
    db.flush()
    audit.record(db, ctx, "notifications.webhook.create", resource_type="notification_webhook", resource_id=h.id,
                 details={"kinds": h.kinds})  # never the secret or URL query
    return _hook_out(h)


def _get_hook(db: Session, ctx: AuthContext, hid: uuid.UUID) -> NotificationWebhook:
    h = db.execute(select(NotificationWebhook).where(NotificationWebhook.id == hid,
                                                     NotificationWebhook.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if h is None:
        raise NotFound("Webhook not found")
    return h


def delete_webhook(db: Session, ctx: AuthContext, hid: uuid.UUID) -> None:
    h = _get_hook(db, ctx, hid)
    db.delete(h)
    audit.record(db, ctx, "notifications.webhook.delete", resource_type="notification_webhook", resource_id=hid)


def test_webhook(db: Session, ctx: AuthContext, hid: uuid.UUID, settings: Settings) -> WebhookTestOut:
    h = _get_hook(db, ctx, hid)
    env = NotificationEnvelope(kind=NotificationKind.system, title="Aurora webhook test",
                               body="Test delivery; no real event.", source_module="notifications")
    res = _send(db, settings, h, _payload(env, str(uuid.uuid4())))
    audit.record(db, ctx, "notifications.webhook.test", resource_type="notification_webhook", resource_id=hid,
                 outcome="success" if res.status == "delivered" else "failure", details={"status": res.status})
    return WebhookTestOut(status=res.status, http_status=res.http_status, detail=res.detail)
