from __future__ import annotations

from fastapi import FastAPI

from .logging import configure_logging
from .middleware import ObservabilityMiddleware


def install(app: FastAPI) -> None:
    s = app.state.settings
    configure_logging(s.log_level, json_logs=s.log_json)
    app.add_middleware(ObservabilityMiddleware)
