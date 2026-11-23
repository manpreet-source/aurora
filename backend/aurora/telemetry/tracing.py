"""Tracing facade. No-op (but still counted in-process) unless OTel is enabled AND the SDK is importable.

`span()` is safe to call anywhere: with telemetry disabled it only increments nothing and yields None.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..observability import metrics

SPAN_KINDS = ["http.request", "task.run", "agent.run", "model.call"]

try:  # pre-installed api/sdk; absence is reported, never faked
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor
    SDK_INSTALLED = True
except Exception:  # pragma: no cover - depends on environment
    SDK_INSTALLED = False

_lock = threading.Lock()
_provider: Any = None
_tracer: Any = None
_state: dict[str, Any] = {"enabled": False, "exporter": "none", "endpoint": False, "spans": 0}


def reset() -> None:
    """Disable and drop the provider (tests / re-configuration)."""
    global _provider, _tracer
    with _lock:
        if _provider is not None:
            with contextlib.suppress(Exception):
                _provider.shutdown()
        _provider = _tracer = None
        _state.update(enabled=False, exporter="none", endpoint=False, spans=0)


def configure(*, enabled: bool, exporter: str = "none", service_name: str = "aurora-api",
              endpoint: str | None = None, span_exporter: Any = None) -> None:
    """Idempotent. `span_exporter` lets tests inject an in-memory exporter. Never raises."""
    global _provider, _tracer
    reset()
    endpoint_set = bool(endpoint)
    enabled = enabled or endpoint_set or span_exporter is not None
    if not enabled or not SDK_INSTALLED:
        _state["endpoint"] = endpoint_set
        return
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    effective = "none"
    if span_exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(span_exporter))
        effective = "custom"
    elif exporter == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
        effective = "console"
    elif exporter == "otlp" or endpoint_set:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
            effective = "otlp"
        except Exception:  # exporter package not installed: spans are created but go nowhere (reported as none)
            effective = "none"
    with _lock:
        _provider, _tracer = provider, provider.get_tracer("aurora")
        _state.update(enabled=True, exporter=effective, endpoint=endpoint_set)


def status() -> dict[str, Any]:
    return {"sdk_installed": SDK_INSTALLED, "enabled": bool(_state["enabled"] and _tracer is not None),
            "exporter": _state["exporter"], "endpoint_configured": bool(_state["endpoint"]),
            "spans_started": int(_state["spans"])}


@contextmanager
def span(kind: str, name: str | None = None, **attrs: Any) -> Iterator[Any]:
    """Start a span of one of SPAN_KINDS. No-op when disabled. Exceptions are recorded and re-raised."""
    tracer = _tracer
    if tracer is None:
        yield None
        return
    with _lock:
        _state["spans"] += 1
    metrics.inc("aurora_spans_total", kind=kind if kind in SPAN_KINDS else "other")
    with tracer.start_as_current_span(name or kind) as sp:
        sp.set_attribute("aurora.span_kind", kind)
        for k, v in attrs.items():
            if v is not None:
                sp.set_attribute(f"aurora.{k}", v if isinstance(v, str | bool | int | float) else str(v))
        yield sp
