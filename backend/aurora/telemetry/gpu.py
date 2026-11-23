"""GPU metrics via nvidia-smi only. No NVIDIA driver => `unavailable` (Apple Metal has no metrics source here)."""

from __future__ import annotations

import shutil
import subprocess  # noqa: S404  # nosec B404 - subprocess used with fixed argv only

from ..contracts.common import Availability
from ..contracts.telemetry import GpuDevice, GpuMetricsOut

_QUERY = "index,name,memory.total,memory.used,utilization.gpu"


def _num(s: str) -> float | None:
    try:
        return float(s.strip())
    except ValueError:
        return None


def parse(output: str) -> list[GpuDevice]:
    devs: list[GpuDevice] = []
    for line in output.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5 or not parts[0].isdigit():
            continue
        total, used, util = _num(parts[2]), _num(parts[3]), _num(parts[4])
        devs.append(GpuDevice(index=int(parts[0]), name=parts[1],
                              memory_total_mb=None if total is None else int(total),
                              memory_used_mb=None if used is None else int(used),
                              utilization_percent=util, source="nvidia-smi"))
    return devs


def collect(binary: str | None = None) -> GpuMetricsOut:
    exe = binary or shutil.which("nvidia-smi")
    if not exe:
        return GpuMetricsOut(availability=Availability.unavailable, devices=[],
                             detail="nvidia-smi not found: no NVIDIA GPU/driver visible to this process")
    try:
        r = subprocess.run([exe, f"--query-gpu={_QUERY}", "--format=csv,noheader,nounits"],  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                           capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return GpuMetricsOut(availability=Availability.unavailable, detail=f"nvidia-smi failed: {type(e).__name__}")
    if r.returncode != 0:
        return GpuMetricsOut(availability=Availability.unavailable,
                             detail=f"nvidia-smi exited with code {r.returncode}")
    devs = parse(r.stdout)
    if not devs:
        return GpuMetricsOut(availability=Availability.unavailable, detail="nvidia-smi reported no devices")
    return GpuMetricsOut(availability=Availability.available, devices=devs, detail="nvidia-smi")
