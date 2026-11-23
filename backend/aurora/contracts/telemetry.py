"""telemetry contract: optional OpenTelemetry (no-op unless configured), Prometheus extension, GPU metrics."""

from __future__ import annotations

from pydantic import Field

from .common import Availability, Schema


class OtelStatus(Schema):
    sdk_installed: bool
    enabled: bool  # True only when AURORA_OTEL_ENABLED=true (or an exporter endpoint is set)
    exporter: str  # none | otlp | console
    endpoint_configured: bool
    spans_started: int = 0  # in-process counter of spans created (0 when disabled)


class GpuDevice(Schema):
    index: int
    name: str
    memory_total_mb: int | None = None
    memory_used_mb: int | None = None
    utilization_percent: float | None = None
    source: str  # nvidia-smi | none


class GpuMetricsOut(Schema):
    availability: Availability  # unavailable when no NVIDIA GPU/driver (Apple Metal has no metrics source here)
    devices: list[GpuDevice] = Field(default_factory=list)
    detail: str = ""


class TelemetryStatusOut(Schema):
    otel: OtelStatus
    prometheus_enabled: bool
    gpu: GpuMetricsOut
    span_kinds: list[str]  # http.request, task.run, agent.run, model.call
    dashboards_validated: bool = False  # infrastructure/monitoring/* JSON/YAML are shipped UNVALIDATED
