"""chat_stream routes (CONTRACT section 6)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from aurora.contracts.common import AuthContext
from aurora.contracts.conversations import ChatStopIn, ChatStopOut, ChatStreamIn, FeedbackIn, FeedbackOut
from aurora.deps import get_tenant_db, require_permissions
from aurora.sse import sse_response

from . import service

router = APIRouter(tags=["chat_stream"])
Chat = Annotated[AuthContext, Depends(require_permissions("chat:use"))]


@router.post("/chat/stream")
def chat_stream(body: ChatStreamIn, request: Request, ctx: Chat):
    plan = service.prepare_stream(request.app.state.session_factory, ctx, body)
    return sse_response(service.run_stream(plan))


@router.post("/chat/stop", response_model=ChatStopOut)
def chat_stop(body: ChatStopIn, ctx: Chat, db: Session = Depends(get_tenant_db)) -> ChatStopOut:
    return service.stop(db, ctx, body)


@router.post("/chat/messages/{id}/retry")
def chat_retry(id: uuid.UUID, request: Request, ctx: Chat):
    plan = service.prepare_retry(request.app.state.session_factory, ctx, id)
    return sse_response(service.run_stream(plan))


@router.post("/chat/messages/{id}/feedback", response_model=FeedbackOut)
def chat_feedback(id: uuid.UUID, body: FeedbackIn, ctx: Chat, db: Session = Depends(get_tenant_db)) -> FeedbackOut:
    return service.set_feedback(db, ctx, id, body)


@router.get("/chat/conversations/{id}/export")
def chat_export(id: uuid.UUID, ctx: Chat, db: Session = Depends(get_tenant_db),
                format: Annotated[str, Query(pattern="^(json|markdown)$")] = "markdown") -> Response:  # noqa: A002
    body, media_type, filename = service.export_conversation(db, ctx, id, format)
    return Response(content=body, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store"})
