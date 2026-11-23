"""conversations + chat_stream + uploads contract."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from .common import RequestSchema, Schema


class MessageRole(StrEnum):
    system = "system"
    user = "user"
    assistant = "assistant"
    tool = "tool"


class MessageStatus(StrEnum):
    complete = "complete"
    streaming = "streaming"
    stopped = "stopped"  # user pressed stop; partial content kept
    error = "error"


class ConversationOut(Schema):
    id: uuid.UUID
    title: str
    model_id: uuid.UUID | None
    system_prompt: str | None
    pinned: bool
    archived: bool
    message_count: int
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ConversationCreate(RequestSchema):
    title: str | None = Field(default=None, max_length=200)
    model_id: uuid.UUID | None = None
    system_prompt: str | None = Field(default=None, max_length=8000)


class ConversationUpdate(RequestSchema):
    title: str | None = Field(default=None, max_length=200)
    pinned: bool | None = None
    archived: bool | None = None
    model_id: uuid.UUID | None = None
    system_prompt: str | None = None


class MessageOut(Schema):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: MessageRole
    content: str
    status: MessageStatus
    model_name: str | None = None
    provider_kind: str | None = None
    simulated: bool = False  # UI renders a "simulated" badge when True
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    parent_id: uuid.UUID | None = None  # set on regenerated assistant messages
    attachments: list[uuid.UUID] = Field(default_factory=list)
    feedback: Literal["up", "down"] | None = None
    created_at: datetime


class SearchHit(Schema):
    conversation_id: uuid.UUID
    conversation_title: str
    message_id: uuid.UUID
    role: MessageRole
    snippet: str  # match context, <=240 chars, matches wrapped in <mark>..</mark> (HTML-escaped otherwise)
    created_at: datetime


# ---- chat_stream ---------------------------------------------------------------------------------------------
class ChatStreamIn(RequestSchema):
    conversation_id: uuid.UUID | None = None  # None => new conversation is created (id sent in `meta`)
    message: str = Field(min_length=1, max_length=100_000)
    model_id: uuid.UUID | None = None  # None => routing decides
    attachments: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=32_000)


class ChatStopIn(RequestSchema):
    conversation_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None  # either one


class ChatStopOut(Schema):
    stopped: bool  # False if nothing was streaming


class FeedbackIn(RequestSchema):
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=10)


class FeedbackOut(Schema):
    message_id: uuid.UUID
    rating: Literal["up", "down"]
    comment: str | None
    tags: list[str]
    created_at: datetime


# SSE events emitted by POST /chat/stream and POST /chat/messages/{id}/retry (see CONTRACT.md section 7):
#   meta   {conversation_id, user_message_id, assistant_message_id, model_id, model_name, provider_kind,
#           simulated, label}                                  (always first)
#   token  {delta, index}
#   usage  {prompt_tokens, completion_tokens, cost_usd}        (optional, before done)
#   done   {assistant_message_id, finish_reason, usage}        (terminal)
#   stopped{assistant_message_id, reason}                      (terminal; user stop or STOP switch)
#   error  {code, message, retryable}                          (terminal; partial content persisted)
class ChatMeta(Schema):
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    model_id: uuid.UUID | None
    model_name: str
    provider_kind: str
    simulated: bool
    label: str | None = None


# ---- uploads -------------------------------------------------------------------------------------------------
class UploadOut(Schema):
    id: uuid.UUID
    filename: str  # sanitized
    content_type: str  # sniffed, not client-claimed
    size_bytes: int
    sha256: str
    purpose: str
    scan_verdict: str  # clean | suspicious (stored but never auto-attached) | blocked (rejected, never stored)
    text_preview: str | None = None
    created_at: datetime


ALLOWED_UPLOAD_TYPES: dict[str, tuple[str, ...]] = {
    # content_type -> allowed extensions
    "text/plain": (".txt", ".log"),
    "text/markdown": (".md", ".markdown"),
    "text/csv": (".csv",),
    "application/json": (".json",),
    "application/pdf": (".pdf",),
    "image/png": (".png",),
    "image/jpeg": (".jpg", ".jpeg"),
}


class ExportMeta(Schema):
    conversation_id: uuid.UUID
    format: Literal["json", "markdown"]
    exported_at: datetime
    messages: list[dict[str, Any]]
