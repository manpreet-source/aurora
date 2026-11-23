"""Structured logging with contextvars (request_id, tenant_id, user_id)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from ..clock import utcnow

request_id_var: ContextVar[str | None] = ContextVar("aurora_request_id", default=None)
tenant_id_var: ContextVar[str | None] = ContextVar("aurora_tenant_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("aurora_user_id", default=None)
_VARS = {"request_id": request_id_var, "tenant_id": tenant_id_var, "user_id": user_id_var}

_STD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime", *_VARS}
_SENSITIVE = ("password", "secret", "token", "api_key", "authorization", "cookie")


@contextmanager
def log_context(*, request_id: str | None = None, tenant_id: object = None, user_id: object = None) -> Iterator[None]:
    """Bind ids for log records emitted inside the block (None leaves the current value untouched)."""
    tokens = []
    for name, val in (("request_id", request_id), ("tenant_id", tenant_id), ("user_id", user_id)):
        if val is not None:
            tokens.append((_VARS[name], _VARS[name].set(str(val))))
    try:
        yield
    finally:
        for var, tok in reversed(tokens):
            var.reset(tok)


def current_context() -> dict[str, str | None]:
    return {k: v.get() for k, v in _VARS.items()}


def _redact(key: str, value: Any) -> Any:
    return "[redacted]" if any(s in key.lower() for s in _SENSITIVE) else value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "ts": utcnow().isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for k in _VARS:
            v = getattr(record, k, None)
            if v:
                data[k] = v
        for k, v in record.__dict__.items():
            if k not in _STD and not k.startswith("_"):
                data[k] = _redact(k, v)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, default=str, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        if not getattr(record, "request_id", None):
            record.request_id = "-"
        return super().format(record)


_factory_installed = False


def _install_record_factory() -> None:
    global _factory_installed
    if _factory_installed:
        return
    old = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        rec = old(*args, **kwargs)
        for k, var in _VARS.items():
            setattr(rec, k, var.get())
        return rec

    logging.setLogRecordFactory(factory)
    _factory_installed = True


def configure_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    """Idempotent. Context ids are attached to every record; formatter applied to the root's stream handlers."""
    _install_record_factory()
    root = logging.getLogger()
    root.setLevel(level.upper())
    handlers = [h for h in root.handlers if type(h) is logging.StreamHandler]
    if not handlers and not root.handlers:
        h = logging.StreamHandler()
        root.addHandler(h)
        handlers = [h]
    for h in handlers:
        h.setFormatter(JsonFormatter() if json_logs else PlainFormatter())
