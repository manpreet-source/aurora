"""App factory with module auto-discovery.

For each ModuleSpec in aurora.modules.MODULES:
  * import aurora.<m>.models   (optional)  -> registers tables on Base.metadata
  * import aurora.<m>.router   (required to mount) -> must expose `router` (APIRouter); mounted at /api/v1
  * import aurora.<m>.hooks    (optional)  -> install(app) / on_startup(app) / on_shutdown(app)
A module that does not exist yet is skipped with a WARNING; one that raises on import is logged as ERROR and
skipped (or aborts startup when AURORA_STRICT_MODULES=true). Status is exposed on app.state.module_status.
"""

from __future__ import annotations

import importlib
import logging
import sys
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from types import ModuleType
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__
from .config import Settings
from .db import Base, make_engine, make_session_factory
from .errors import install_error_handlers
from .ids import new_id
from .modules import MODULES

log = logging.getLogger("aurora.main")


@dataclass
class LoadedModule:
    name: str
    status: str  # loaded | skipped | error
    detail: str = ""


def _try_import(name: str) -> tuple[ModuleType | None, str | None]:
    """(module, None) | (None, 'missing') | (None, '<error>')."""
    try:
        return importlib.import_module(name), None
    except ModuleNotFoundError as exc:
        if exc.name and (name == exc.name or name.startswith(exc.name + ".")):
            return None, "missing"
        return None, f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}"


class RequestIdMiddleware:
    """Pure ASGI: sets request.state.request_id and X-Request-ID response header (honours inbound header)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        rid = None
        for k, v in scope.get("headers", []):
            if k == b"x-request-id":
                rid = v.decode("latin-1")[:64]
        rid = rid or new_id().hex
        scope.setdefault("state", {})["request_id"] = rid

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", rid.encode()))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)


def discover_modules(app: FastAPI, settings: Settings) -> list[LoadedModule]:
    results: list[LoadedModule] = []
    for spec in MODULES:
        base = f"aurora.{spec.name}"
        _try_import(f"{base}.models")  # table registration; errors surface via router import below
        mod, err = _try_import(f"{base}.router")
        if err == "missing":
            log.info("module %s skipped: aurora.%s.router not found", spec.name, spec.name)
            results.append(LoadedModule(spec.name, "skipped", "not implemented yet"))
            continue
        if err or mod is None or not hasattr(mod, "router"):
            detail = err or "router.py has no `router`"
            log.error("module %s failed to import: %s", spec.name, detail)
            if settings.strict_modules:
                raise RuntimeError(f"module {spec.name} failed: {detail}")
            results.append(LoadedModule(spec.name, "error", detail))
            continue
        app.include_router(mod.router, prefix=settings.api_prefix)
        hooks, herr = _try_import(f"{base}.hooks")
        if hooks is not None and hasattr(hooks, "install"):
            hooks.install(app)
        elif herr not in (None, "missing"):
            log.error("module %s hooks failed: %s", spec.name, herr)
            if settings.strict_modules:
                raise RuntimeError(f"module {spec.name} hooks failed: {herr}")
        results.append(LoadedModule(spec.name, "loaded"))
        log.info("module %s loaded", spec.name)
    return results


def _hook(name: str, hook: str) -> Callable[[FastAPI], Any] | None:
    mod = sys.modules.get(f"aurora.{name}.hooks")
    return getattr(mod, hook, None) if mod else None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=settings.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    engine = make_engine(settings.database_url, schema=settings.database_schema or None)
    session_factory = make_session_factory(engine)
    # Un-tenanted work (login/refresh/register, scheduler, task dispatcher) cannot run under FORCE RLS: it has no tenant yet.
    # With AURORA_DATABASE_SYSTEM_URL it gets its own privileged engine; otherwise it shares the app engine (as before).
    system_engine = (make_engine(settings.database_system_url, schema=settings.database_schema or None)
                     if settings.database_system_url else None)
    system_factory = make_session_factory(system_engine) if system_engine is not None else session_factory
    started = time.monotonic()

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        if settings.auto_create_tables:
            Base.metadata.create_all(engine)
        for m in app.state.module_status:
            if m.status == "loaded" and (fn := _hook(m.name, "on_startup")):
                fn(app)
        yield
        for m in reversed(app.state.module_status):
            if m.status == "loaded" and (fn := _hook(m.name, "on_shutdown")):
                try:
                    fn(app)
                except Exception:  # noqa: BLE001
                    log.exception("shutdown hook failed for %s", m.name)
        engine.dispose()
        if system_engine is not None:
            system_engine.dispose()

    app = FastAPI(title="Aurora API", version=__version__, lifespan=lifespan,
                  docs_url="/docs" if settings.env != "prod" else None,
                  redoc_url=None, openapi_url=f"{settings.api_prefix}/openapi.json")
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.system_session_factory = system_factory
    app.state.started_monotonic = started

    install_error_handlers(app)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:  # scaffold liveness; real health is /api/v1/health/* (observability)
        return {"status": "ok", "version": __version__}

    # Module hooks (install) run first so any middleware they add sits INSIDE CORS + request-id.
    app.state.module_status = discover_modules(app, settings)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["X-Request-ID"])
    app.add_middleware(RequestIdMiddleware)  # outermost: every response (even CORS preflight) carries the id
    # idempotency table must exist even if no module imports it
    importlib.import_module("aurora.idempotency")
    return app


def app_factory() -> FastAPI:  # uvicorn aurora.main:app_factory --factory
    return create_app()


_default_app: FastAPI | None = None


def __getattr__(name: str) -> FastAPI:  # supports `uvicorn aurora.main:app` without import-time side effects
    global _default_app
    if name == "app":
        if _default_app is None:
            _default_app = create_app()
        return _default_app
    raise AttributeError(name)
