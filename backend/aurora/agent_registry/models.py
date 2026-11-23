"""agent_registry tables. Identity is unique across ALL time (keys of retired agents are never reused)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin
from ..ids import new_id


class AgentDefinition(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "agent_definition"

    identity_id: Mapped[uuid.UUID] = mapped_column(default=new_id, unique=True, index=True)
    key: Mapped[str] = mapped_column()
    name: Mapped[str] = mapped_column()
    description: Mapped[str] = mapped_column(default="")
    role: Mapped[str] = mapped_column(default="")
    template_key: Mapped[str | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(default="draft", index=True)
    version: Mapped[int] = mapped_column(default=1)
    scopes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    tool_allowlist: Mapped[list[Any]] = mapped_column(JSON, default=list)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    collaboration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    risk_ceiling: Mapped[str] = mapped_column(default="medium")
    builtin: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("tenant_id", "key", name="uq_agent_definition_tenant_key"),)


class AgentVersion(IdMixin, TimestampMixin, TenantMixin, Base):
    """Immutable snapshot of a definition at one version (ORM update/delete is refused)."""

    __tablename__ = "agent_version"

    agent_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column()
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    change_note: Mapped[str | None] = mapped_column(default=None)
    created_by: Mapped[uuid.UUID | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("agent_id", "version", name="uq_agent_version_agent_version"),)


class AgentVersionImmutableError(RuntimeError):
    pass


def _block(*_a: Any) -> None:
    raise AgentVersionImmutableError("agent versions are immutable")


event.listen(AgentVersion, "before_update", _block)
event.listen(AgentVersion, "before_delete", _block)
