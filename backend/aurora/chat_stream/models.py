"""chat_stream tables: per-user message feedback. Messages themselves live in `conversations`."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aurora.db import Base, IdMixin, TenantMixin, TimestampMixin


class ChatFeedback(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "chat_stream_feedback"
    __table_args__ = (UniqueConstraint("tenant_id", "message_id", "user_id", name="uq_chat_feedback_msg_user"),)

    message_id: Mapped[uuid.UUID] = mapped_column(index=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(index=True)
    rating: Mapped[str] = mapped_column(default="up")  # up | down
    comment: Mapped[str | None] = mapped_column(default=None)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
