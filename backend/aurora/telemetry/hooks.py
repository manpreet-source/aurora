"""Wire OTel only when enabled. Adds an http.request span middleware and wraps task/agent/model entry points
(best effort, idempotent). Wrapped functions are untouched semantically; with tracing off the wrapper is a pass-through."""

from __future__ import annotations

import functools
import importlib
import logging
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from starlette.types import ASGIApp, Receive, Scope, Send

from . import tracing

log = logging.getLogger("aurora.telemetry")
_MARK = "__aurora_traced__"


class TracingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not tracing.status()["enabled"]:
            await self.app(scope, receive, send)
            return
        status = 500

        async def send_wrapper(message: Any) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        with tracing.span("http.request", f"{scope['method']} http.request", method=scope["method"]) as sp:
            try:
                await self.app(scope, receive, send_wrapper)
            finally:
                route = scope.get("route")
                if sp is not None:
                    sp.set_attribute("http.status_code", status)
                    sp.set_attribute("aurora.route", getattr(route, "path", "unmatched"))  # templated: no raw ids


def _wrap(owner: Any, attr: str, kind: str, attrs_fn: Callable[..., dict[str, Any]] | None = None) -> bool:
    fn = getattr(owner, attr, None)
    if fn is None or getattr(fn, _MARK, False):
        return False

    @functools.wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> Any:
        if not tracing.status()["enabled"]:
            return fn(*a, **kw)
        try:
            attrs = attrs_fn(*a, **kw) if attrs_fn else {}
        except Exception:
            attrs = {}
        with tracing.span(kind, **attrs):
            return fn(*a, **kw)

    setattr(wrapper, _MARK, True)
    setattr(owner, attr, wrapper)
    return True


def instrument() -> list[str]:
    done: list[str] = []
    targets: list[tuple[str, str | None, str, str, Callable[..., dict[str, Any]] | None]] = [
        ("aurora.tasks.engine", "DbWorkflowEngine", "_execute", "task.run", lambda self, tid, *a, **k: {"task_id": tid}),
        ("aurora.agent_roster.service", "RosterRuntime", "invoke", "agent.run",
         lambda self, db, ctx, key, *a, **k: {"agent_key": key}),
        ("aurora.gateway_routing.invoke", None, "complete", "model.call",
         lambda db, ctx, msgs, **k: {"task_type": k.get("task_type", "chat")}),
    ]
    for modname, cls, attr, kind, af in targets:
        try:
            mod = importlib.import_module(modname)
            owner = getattr(mod, cls) if cls else mod
            if _wrap(owner, attr, kind, af):
                done.append(f"{modname}.{attr}")
        except Exception as e:  # module absent or shape changed: skip, never break startup
            log.info("telemetry: not instrumenting %s.%s (%s)", modname, attr, type(e).__name__)
    return done


def install(app: FastAPI) -> None:
    s = app.state.settings
    tracing.configure(enabled=bool(getattr(s, "otel_enabled", False)), exporter=getattr(s, "otel_exporter", "none"),
                      service_name=getattr(s, "otel_service_name", "aurora-api"),
                      endpoint=getattr(s, "otel_exporter_otlp_endpoint", None))
    app.add_middleware(TracingMiddleware)
    instrument()
