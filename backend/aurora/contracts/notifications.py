"""notifications contract: in-app inbox + optional signed webhooks (SSRF-protected)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class NotificationKind(StrEnum):
    approval_requested = "approval_requested"
    approval_decided = "approval_decided"
    task_failed = "task_failed"
    security_finding = "security_finding"
    learning_report = "learning_report"
    evolution_proposal = "evolution_proposal"
    review_requested = "review_requested"
    backup = "backup"
    system = "system"
    password_reset = "password_reset"  # noqa: S105 - enum label, not a secret; delivered in-app only; no real email transport exists  # nosec B105 - enum label, not a credential


class Severity(StrEnum):
    info = "info"
    warning = "warning"
    critical = "critical"


class NotificationOut(Schema):
    id: uuid.UUID
    kind: NotificationKind
    severity: Severity
    title: str
    body: str = ""
    link: str | None = None
    source_module: str | None = None
    source_ref: str | None = None
    read_at: datetime | None = None
    created_at: datetime


class UnreadCountOut(Schema):
    unread: int


class ChannelPref(Schema):
    in_app: bool = True
    webhook: bool = False


class PreferencesOut(Schema):
    channels: dict[str, ChannelPref]  # key = NotificationKind value; missing = defaults (in_app on, webhook off)
    min_severity: Severity = Severity.info


class PreferencesIn(RequestSchema):
    channels: dict[str, ChannelPref] = Field(default_factory=dict)
    min_severity: Severity | None = None


class WebhookCreate(RequestSchema):
    url: str = Field(max_length=500)  # http(s) only; resolved IPs checked (no loopback/link-local/private) per delivery
    secret: str = Field(min_length=16, max_length=200)  # HMAC-SHA256 signing key; write-only
    kinds: list[NotificationKind] = Field(default_factory=list)  # empty = all
    description: str = ""


class WebhookOut(Schema):
    id: uuid.UUID
    url: str
    kinds: list[NotificationKind]
    enabled: bool
    has_secret: bool = True
    description: str = ""
    last_status: str | None = None  # delivered | failed | blocked_ssrf | never
    last_attempt_at: datetime | None = None
    created_at: datetime


class WebhookTestOut(Schema):
    status: str  # delivered | failed | blocked_ssrf
    http_status: int | None = None
    detail: str = ""


class NotificationEnvelope(Schema):
    """What producers hand to `NotificationSink.notify` (see protocols.py)."""

    kind: NotificationKind
    severity: Severity = Severity.info
    title: str
    body: str = ""
    link: str | None = None
    user_id: uuid.UUID | None = None  # None = all users with the relevant permission in the tenant
    source_module: str | None = None
    source_ref: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
