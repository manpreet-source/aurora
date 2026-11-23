"""audit_event table. Immutable: ORM update/delete (instance or bulk) raises AuditImmutableError."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Index, Integer, String, UniqueConstraint, event
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, IdMixin, TenantMixin


class AuditImmutableError(RuntimeError):
    """Raised on any attempt to modify or delete an audit event."""


class AuditEvent(Base, IdMixin, TenantMixin):
    __tablename__ = "audit_event"
    __table_args__ = (
        UniqueConstraint("tenant_id", "seq", name="uq_audit_event_tenant_seq"),
        Index("ix_audit_event_tenant_action", "tenant_id", "action"),
    )

    seq: Mapped[int] = mapped_column(Integer)
    ts: Mapped[datetime] = mapped_column(index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    action: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str | None] = mapped_column(String(64), default=None)
    resource_id: Mapped[str | None] = mapped_column(String(128), default=None)
    outcome: Mapped[str] = mapped_column(String(16), default="success")
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    request_id: Mapped[str | None] = mapped_column(String(128), default=None)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


@event.listens_for(AuditEvent, "before_update")
def _no_update(*_a: Any) -> None:
    raise AuditImmutableError("audit events are append-only: update refused")


@event.listens_for(AuditEvent, "before_delete")
def _no_delete(*_a: Any) -> None:
    raise AuditImmutableError("audit events are append-only: delete refused")


@event.listens_for(Session, "do_orm_execute")
def _no_bulk_mutation(state: Any) -> None:
    if (state.is_update or state.is_delete) and state.bind_mapper is not None \
            and state.bind_mapper.class_ is AuditEvent:
        raise AuditImmutableError("audit events are append-only: bulk update/delete refused")
