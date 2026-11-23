"""Hardware detection (psutil + platform; nvidia-smi / system_profiler when present) and compute profiles.

Nothing here is faked: anything that cannot be detected is reported as absent (`accelerator="none"`, `None`).
"""

from __future__ import annotations

import json
import logging
import platform
import shutil
import subprocess  # nosec B404 - fixed-argv calls only
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..clock import utcnow
from ..contracts.compute import GpuInfo, HardwareOut

log = logging.getLogger("aurora.compute")

Runner = Callable[[list[str]], str | None]
_CACHE_TTL_S = 300.0
_cache: tuple[float, HardwareOut] | None = None
_lock = threading.Lock()


def run_command(cmd: list[str], timeout: float = 5.0) -> str | None:
    """Run a command; None if the binary is missing, fails or times out (logged, never raised)."""
    if shutil.which(cmd[0]) is None:
        return None
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603 - fixed argv list, no shell  # nosec B603
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("command %s failed: %s", cmd[0], exc)
        return None
    if out.returncode != 0:
        log.warning("command %s exited %s", cmd[0], out.returncode)
        return None
    return out.stdout


def _cpu_model(run: Runner) -> str:
    system = platform.system()
    if system == "Darwin":
        out = run(["sysctl", "-n", "machdep.cpu.brand_string"])
        if out and out.strip():
            return out.strip()
    elif system == "Linux":
        try:
            for line in Path("/proc/cpuinfo").read_text().splitlines():
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
        except OSError as exc:
            log.debug("cannot read /proc/cpuinfo: %s", exc)
    return platform.processor() or platform.machine() or "unknown"


def parse_nvidia_smi(text: str) -> list[GpuInfo]:
    """Parse `nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits`."""
    gpus: list[GpuInfo] = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if not parts or not parts[0]:
            continue
        mem: int | None = None
        if len(parts) > 1:
            try:
                mem = int(float(parts[1]))
            except ValueError:
                mem = None
        gpus.append(GpuInfo(vendor="nvidia", name=parts[0], memory_mb=mem, backend="cuda"))
    return gpus


def parse_system_profiler(text: str) -> list[GpuInfo]:
    """Parse `system_profiler SPDisplaysDataType -json` (Apple GPUs use unified memory, so memory is None)."""
    try:
        data = json.loads(text)
    except ValueError:
        log.warning("system_profiler output was not valid JSON")
        return []
    gpus: list[GpuInfo] = []
    for item in data.get("SPDisplaysDataType", []):
        name = str(item.get("sppci_model") or item.get("_name") or "")
        vendor = str(item.get("spdisplays_vendor", "")).lower()
        if "apple" in name.lower() or "apple" in vendor:
            gpus.append(GpuInfo(vendor="apple", name=name or "Apple GPU", memory_mb=None, backend="metal"))
        elif "amd" in name.lower() or "amd" in vendor:
            gpus.append(GpuInfo(vendor="amd", name=name, memory_mb=None, backend="none"))
    return gpus


def _detect_gpus(run: Runner, cpu_model: str) -> list[GpuInfo]:
    gpus: list[GpuInfo] = []
    out = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    if out:
        gpus.extend(parse_nvidia_smi(out))
    if platform.system() == "Darwin":
        out = run(["system_profiler", "SPDisplaysDataType", "-json"])
        found = parse_system_profiler(out) if out else []
        if not found and platform.machine() == "arm64":
            # Apple Silicon always has an integrated Metal GPU; system_profiler gave nothing usable.
            found = [GpuInfo(vendor="apple", name=f"{cpu_model} integrated GPU", memory_mb=None, backend="metal")]
        gpus.extend(found)
    return gpus


def _accelerator(gpus: list[GpuInfo]) -> str:
    backends = {g.backend for g in gpus}
    if "cuda" in backends:
        return "cuda"
    if "metal" in backends:
        return "metal"
    return "none"


def _detect(run: Runner) -> HardwareOut:
    cpu = _cpu_model(run)
    gpus = _detect_gpus(run, cpu)
    try:
        du = psutil.disk_usage(str(Path.home()))
        disk_total, disk_free = du.total // 1024**3, du.free // 1024**3
    except OSError as exc:
        log.warning("disk usage unavailable: %s", exc)
        disk_total = disk_free = 0
    return HardwareOut(
        cpu_model=cpu, cpu_logical=psutil.cpu_count(logical=True) or 1, cpu_physical=psutil.cpu_count(logical=False),
        ram_total_mb=psutil.virtual_memory().total // 1024**2, disk_total_gb=disk_total, disk_free_gb=disk_free,
        os=platform.platform(), arch=platform.machine(), python=platform.python_version(), gpus=gpus,
        accelerator=_accelerator(gpus), detected_at=utcnow())


def detect_hardware(refresh: bool = False, run: Runner | None = None) -> HardwareOut:
    """Detect hardware. Cached for 5 minutes (hardware is static); an injected `run` (tests) bypasses the cache."""
    global _cache
    if run is not None:
        return _detect(run)
    with _lock:
        if not refresh and _cache and time.monotonic() - _cache[0] < _CACHE_TTL_S:
            return _cache[1]
    hw = _detect(run_command)
    with _lock:
        _cache = (time.monotonic(), hw)
    return hw


def clear_cache() -> None:
    global _cache
    with _lock:
        _cache = None


# ---------------------------------------------------------------- compute profiles
@dataclass(frozen=True)
class ComputeProfile:
    id: str  # A | B | C | D
    name: str
    description: str
    max_model_params_b: float  # rough ceiling for a 4-bit quantised local model (heuristic, not a benchmark)
    est_tokens_per_s: float  # heuristic generation throughput, used only for time estimates


PROFILES: dict[str, ComputeProfile] = {
    "A": ComputeProfile("A", "CPU minimal", "CPU only, under 8 GB RAM", 1.5, 4.0),
    "B": ComputeProfile("B", "CPU standard", "CPU only, 8 GB RAM or more", 8.0, 8.0),
    "C": ComputeProfile("C", "Accelerated consumer",
                        "CUDA/Metal accelerator: under 24 GB VRAM or under 64 GB unified memory", 14.0, 25.0),
    "D": ComputeProfile("D", "Accelerated workstation",
                        "CUDA GPU with 24 GB+ VRAM or Metal with 64 GB+ unified memory", 70.0, 40.0),
}


def classify_profile(hw: HardwareOut) -> ComputeProfile:
    ram_gb = hw.ram_total_mb / 1024
    if hw.accelerator == "cuda":
        vram_gb = max((g.memory_mb or 0) for g in hw.gpus if g.backend == "cuda") / 1024
        return PROFILES["D"] if vram_gb >= 24 else PROFILES["C"]
    if hw.accelerator == "metal":
        return PROFILES["D"] if ram_gb >= 64 else PROFILES["C"]
    return PROFILES["A"] if ram_gb < 8 else PROFILES["B"]
