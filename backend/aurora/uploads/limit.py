"""Pure-ASGI body-size guard for upload routes: counts bytes as they arrive (works for chunked bodies too)."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..errors import error_payload

SLACK = 64 * 1024  # multipart framing overhead


class _TooLarge(Exception):
    pass


class UploadBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, max_bytes: int, path_suffix: str = "/uploads") -> None:
        self.app, self.limit, self.suffix = app, max_bytes + SLACK, path_suffix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or not scope["path"].rstrip("/").endswith(self.suffix):
            await self.app(scope, receive, send)
            return
        started = False
        rid = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"x-request-id"), None)

        async def respond() -> None:
            body = error_payload("payload_too_large", f"Request body exceeds the {self.limit // (1024 * 1024)} MB upload limit",
                                 rid, {"max_bytes": self.limit})
            await JSONResponse(body, status_code=413, headers={"Connection": "close"})(scope, receive, send)

        for k, v in scope["headers"]:
            if k == b"content-length" and v.isdigit() and int(v) > self.limit:
                await respond()
                return
        total = 0

        async def counting_receive() -> Message:
            nonlocal total
            msg = await receive()
            if msg["type"] == "http.request":
                total += len(msg.get("body", b""))
                if total > self.limit:
                    raise _TooLarge
            return msg

        async def tracking_send(msg: Message) -> None:
            nonlocal started
            started = started or msg["type"] == "http.response.start"
            await send(msg)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _TooLarge:
            if not started:
                await respond()

