"""conversations_conversation / conversations_message."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base, IdMixin, TenantMixin, TimestampMixin


class Conversation(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "conversations_conversation"
    __table_args__ = (Index("ix_conv_owner_recent", "tenant_id", "user_id", "deleted_at", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(default="New conversation")
    title_auto: Mapped[bool] = mapped_column(default=True)  # True until a user renames it
    model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    system_prompt: Mapped[str | None] = mapped_column(Text, default=None)
    pinned: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)
    message_count: Mapped[int] = mapped_column(default=0)
    last_message_at: Mapped[datetime | None] = mapped_column(default=None)
    deleted_at: Mapped[datetime | None] = mapped_column(default=None)


class Message(Base, IdMixin, TenantMixin, TimestampMixin):
    __tablename__ = "conversations_message"
    __table_args__ = (UniqueConstraint("conversation_id", "seq"),)

    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations_conversation.id"), index=True)
    user_id: Mapped[uuid.UUID]  # owner of the conversation (denormalised for isolation filters)
    seq: Mapped[int]  # 1-based position inside the conversation; defines oldest-first order
    role: Mapped[str]
    content: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(default="complete")
    model_name: Mapped[str | None] = mapped_column(default=None)
    provider_kind: Mapped[str | None] = mapped_column(default=None)
    simulated: Mapped[bool] = mapped_column(default=False)
    prompt_tokens: Mapped[int | None] = mapped_column(default=None)
    completion_tokens: Mapped[int | None] = mapped_column(default=None)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    attachments: Mapped[list[str]] = mapped_column(type_=JSON, default=list)
    feedback: Mapped[str | None] = mapped_column(default=None)
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)  # e.g. injection-scan verdict; never secrets
