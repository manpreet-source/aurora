"""notifications routes (docs/CONTRACT.md, notifications table)."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..config import Settings
from ..contracts.common import AuthContext, Ok, Page
from ..contracts.notifications import (
    NotificationOut,
    PreferencesIn,
    PreferencesOut,
    UnreadCountOut,
    WebhookCreate,
    WebhookOut,
    WebhookTestOut,
)
from ..deps import get_auth_context, get_settings, get_tenant_db, require_permissions
from . import service

log = logging.getLogger("aurora.notifications")
router = APIRouter(tags=["notifications"])
_manage = require_permissions("notifications:manage")


def _tail(db: Session, ctx: AuthContext, settings: Settings) -> None:
    """Best-effort: materialise Phase 1 audit events into the inbox before reading it."""
    try:
        service.sync_from_audit(db, ctx.tenant_id, settings=settings)
        db.commit()
    except Exception:  # noqa: BLE001
        log.exception("audit tail failed")
        db.rollback()
        db.info["tenant_id"] = ctx.tenant_id


@router.get("/notifications", response_model=Page[NotificationOut])
def list_notifications(limit: int = Query(50, ge=1, le=200), cursor: str | None = None, unread: bool | None = None,
                       kind: str | None = None, ctx: AuthContext = Depends(get_auth_context),
                       db: Session = Depends(get_tenant_db), settings: Settings = Depends(get_settings)) -> Page[NotificationOut]:
    _tail(db, ctx, settings)
    items, nxt = service.list_inbox(db, ctx, limit=limit, cursor=cursor, unread=unread, kind=kind)
    return Page[NotificationOut](items=items, next_cursor=nxt)


@router.get("/notifications/unread-count", response_model=UnreadCountOut)
def unread_count(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db),
                 settings: Settings = Depends(get_settings)) -> UnreadCountOut:
    _tail(db, ctx, settings)
    return service.unread_count(db, ctx)


@router.post("/notifications/read-all", response_model=Ok)
def read_all(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db)) -> Ok:
    service.read_all(db, ctx)
    return Ok()


@router.get("/notifications/preferences", response_model=PreferencesOut)
def get_preferences(ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db)) -> PreferencesOut:
    return service.get_preferences(db, ctx)


@router.put("/notifications/preferences", response_model=PreferencesOut)
def put_preferences(body: PreferencesIn, ctx: AuthContext = Depends(get_auth_context),
                    db: Session = Depends(get_tenant_db)) -> PreferencesOut:
    return service.put_preferences(db, ctx, body)


@router.get("/notifications/webhooks", response_model=list[WebhookOut])
def list_webhooks(ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> list[WebhookOut]:
    return service.list_webhooks(db, ctx)


@router.post("/notifications/webhooks", response_model=WebhookOut, status_code=201)
def create_webhook(body: WebhookCreate, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db),
                   settings: Settings = Depends(get_settings)) -> WebhookOut:
    return service.create_webhook(db, ctx, body, settings)


@router.post("/notifications/webhooks/{id}/test", response_model=WebhookTestOut)
def test_webhook(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db),
                 settings: Settings = Depends(get_settings)) -> WebhookTestOut:
    return service.test_webhook(db, ctx, id, settings)


@router.delete("/notifications/webhooks/{id}", status_code=204)
def delete_webhook(id: uuid.UUID, ctx: AuthContext = Depends(_manage), db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_webhook(db, ctx, id)
    return Response(status_code=204)


@router.post("/notifications/{id}/read", response_model=NotificationOut)
def mark_read(id: uuid.UUID, ctx: AuthContext = Depends(get_auth_context), db: Session = Depends(get_tenant_db)) -> NotificationOut:
    return service.mark_read(db, ctx, id)
