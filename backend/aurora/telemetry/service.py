"""Status + Prometheus extension (process metrics via psutil when present, GPU gauges, span counters)."""

from __future__ import annotations

import os
from pathlib import Path

from ..contracts.telemetry import GpuMetricsOut, OtelStatus, TelemetryStatusOut
from ..observability import metrics
from . import gpu, tracing

MONITORING_DIR = Path(__file__).resolve().parents[3] / "infrastructure" / "monitoring"


def status() -> TelemetryStatusOut:
    return TelemetryStatusOut(otel=OtelStatus(**tracing.status()), prometheus_enabled=True, gpu=gpu.collect(),
                              span_kinds=list(tracing.SPAN_KINDS), dashboards_validated=False)


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def extension_text(g: GpuMetricsOut | None = None) -> str:
    g = g or gpu.collect()
    lines: list[str] = []
    try:
        import psutil
        vm = psutil.virtual_memory()
        lines += ["# HELP aurora_host_cpu_percent Host CPU utilisation percent (psutil)",
                  "# TYPE aurora_host_cpu_percent gauge", f"aurora_host_cpu_percent {psutil.cpu_percent(interval=None)}",
                  "# HELP aurora_host_memory_used_bytes Host memory in use (psutil)",
                  "# TYPE aurora_host_memory_used_bytes gauge", f"aurora_host_memory_used_bytes {vm.used}",
                  "# HELP aurora_process_rss_bytes Resident memory of this process",
                  "# TYPE aurora_process_rss_bytes gauge",
                  f"aurora_process_rss_bytes {psutil.Process(os.getpid()).memory_info().rss}"]
    except Exception:  # psutil missing: omit rather than invent
        lines.append("# psutil unavailable: host metrics omitted")
    lines += ["# HELP aurora_gpu_available 1 when nvidia-smi reports at least one device",
              "# TYPE aurora_gpu_available gauge", f"aurora_gpu_available {1 if g.devices else 0}"]
    if g.devices:
        for name, help_, attr in (("aurora_gpu_memory_used_mb", "GPU memory used (MB)", "memory_used_mb"),
                                  ("aurora_gpu_memory_total_mb", "GPU memory total (MB)", "memory_total_mb"),
                                  ("aurora_gpu_utilization_percent", "GPU utilisation percent", "utilization_percent")):
            lines += [f"# HELP {name} {help_}", f"# TYPE {name} gauge"]
            for d in g.devices:
                v = getattr(d, attr)
                if v is not None:
                    lines.append(f'{name}{{index="{d.index}",name="{_esc(d.name)}"}} {v}')
    return "\n".join(lines) + "\n"


def render_metrics() -> str:
    base = metrics.render()
    if base and not base.endswith("\n"):
        base += "\n"
    return base + extension_text()
