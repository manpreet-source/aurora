"""Measurement helpers: timing, percentiles and a report sink. Numbers are always measured, never preset."""

from __future__ import annotations

import json
import math
import os
import platform
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SCALE = float(os.environ.get("AURORA_PERF_SCALE", "1"))  # multiplies workload sizes; 1 = CI-friendly


def scaled(n: int) -> int:
    return max(1, int(n * SCALE))


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        raise ValueError("no samples")
    s = sorted(values)
    k = max(0, min(len(s) - 1, math.ceil(p / 100 * len(s)) - 1))
    return s[k]


def summarize(samples_s: Sequence[float]) -> dict[str, float]:
    """Latency summary in milliseconds."""
    ms = [x * 1000 for x in samples_s]
    return {"n": len(ms), "min_ms": round(min(ms), 2), "p50_ms": round(percentile(ms, 50), 2),
            "p95_ms": round(percentile(ms, 95), 2), "p99_ms": round(percentile(ms, 99), 2),
            "max_ms": round(max(ms), 2), "mean_ms": round(sum(ms) / len(ms), 2)}


def now() -> float:
    return time.perf_counter()


def record(name: str, data: dict[str, Any]) -> None:
    """Print one result line; append to $AURORA_PERF_REPORT (JSON lines) when set."""
    row = {"test": name, "scale": SCALE, "python": sys.version.split()[0], "machine": platform.machine(),
           "db": "sqlite-file", **data}
    print(f"\nPERF {json.dumps(row, sort_keys=True)}", file=sys.stderr)
    path = os.environ.get("AURORA_PERF_REPORT")
    if path:
        with Path(path).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")


def run_concurrent(fn: Any, items: Sequence[Any], timeout: float = 45.0) -> list[Any]:
    """Run fn(item) on one daemon thread per item. A hung worker (deadlock) fails the test after `timeout` instead
    of hanging the suite. A worker exception is returned as the result (never swallowed)."""
    import threading

    results: list[Any] = [None] * len(items)
    done = [False] * len(items)

    def work(i: int, item: Any) -> None:
        try:
            results[i] = fn(item)
        except BaseException as exc:  # noqa: BLE001 - surfaced to the caller as the result
            results[i] = exc
        finally:
            done[i] = True

    threads = [threading.Thread(target=work, args=(i, it), daemon=True) for i, it in enumerate(items)]
    for t in threads:
        t.start()
    deadline = time.monotonic() + timeout
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))
    stuck = done.count(False)
    if stuck:
        raise AssertionError(f"{stuck}/{len(items)} workers still running after {timeout}s (deadlock or livelock)")
    return results
