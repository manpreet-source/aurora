"""Pure-ASGI request logging + metrics middleware (SSE-safe: never buffers the body)."""

from __future__ import annotations

import logging
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import metrics
from .logging import log_context

log = logging.getLogger("aurora.request")
UNMATCHED = "unmatched"  # fixed label for 404s so random paths cannot explode cardinality


class ObservabilityMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        rid = state.get("request_id")
        if not rid:  # outer request-id middleware absent (e.g. mounted standalone)
            from ..ids import new_id
            rid = state["request_id"] = new_id().hex
        method = scope["method"]
        status = 500
        start = time.perf_counter()
        metrics.REGISTRY.add_gauge("aurora_http_requests_in_flight", 1, help="Requests currently being served")

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        failed = False
        try:
            with log_context(request_id=rid):
                try:
                    await self.app(scope, receive, send_wrapper)
                except Exception:
                    failed = True
                    status = 500
                    raise
                finally:
                    dur = time.perf_counter() - start
                    route = getattr(scope.get("route"), "path", None) or UNMATCHED
                    auth = state.get("auth")
                    metrics.REGISTRY.add_gauge("aurora_http_requests_in_flight", -1)
                    metrics.REGISTRY.inc("aurora_http_requests_total", help="HTTP requests",
                                         method=method, route=route, status=status)
                    metrics.REGISTRY.observe("aurora_http_request_duration_seconds", dur,
                                             help="HTTP request latency in seconds", method=method, route=route)
                    extra = {"method": method, "path": scope["path"], "route": route, "status": status,
                             "duration_ms": round(dur * 1000, 2)}
                    level = logging.ERROR if failed or status >= 500 else logging.INFO
                    # tenant_id/user_id are populated by the record factory from contextvars,
                    # so they must not be passed via `extra` (KeyError on overwrite).
                    if auth is not None:
                        with log_context(tenant_id=str(auth.tenant_id), user_id=str(auth.user_id)):
                            log.log(level, "request", extra=extra)
                    else:
                        log.log(level, "request", extra=extra)
        finally:
            pass
