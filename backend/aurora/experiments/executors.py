"""Reproducibility info, result comparison and the built-in `simulation` executor (a real call to sim_core)."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from collections.abc import Callable
from functools import lru_cache
from importlib import metadata
from typing import Any

from .. import registry
from ..contracts.protocols import PLUGIN_EXPERIMENT_EXECUTOR, SERVICE_SIMULATION

TOLERANCE = 1e-6


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(config).encode()).hexdigest()


@lru_cache(maxsize=1)
def environment() -> tuple[str, str, dict[str, str]]:
    """(env_hash, python version, installed distribution versions) of THIS process."""
    pkgs: dict[str, str] = {}
    for d in metadata.distributions():
        name = d.metadata["Name"]
        if name:
            pkgs[name.lower()] = d.version
    py = sys.version.split()[0]
    digest = hashlib.sha256(canonical({"python": py, "platform": platform.platform(), "packages": pkgs}).encode())
    return digest.hexdigest(), py, dict(sorted(pkgs.items()))


def repro_info(seed: int | None, config: dict[str, Any], dataset_version_id: Any, code_ref: str | None) -> dict[str, Any]:
    env, py, pkgs = environment()
    return {"seed": seed, "env_hash": env, "python": py, "packages": pkgs, "config_hash": config_hash(config),
            "dataset_version_id": str(dataset_version_id) if dataset_version_id else None, "code_ref": code_ref}


def _leaves(obj: Any, prefix: str, out: dict[str, Any]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        out[prefix] = float(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _leaves(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(obj, list) and obj and all(isinstance(x, int | float) and not isinstance(x, bool) for x in obj):
        out[prefix] = [float(x) for x in obj]


def compare_results(a: dict[str, Any], b: dict[str, Any]) -> tuple[dict[str, float | None], bool]:
    """Absolute difference per numeric leaf (max over a numeric list). None = missing on one side / length mismatch."""
    la: dict[str, Any] = {}
    lb: dict[str, Any] = {}
    _leaves(a, "", la)
    _leaves(b, "", lb)
    diffs: dict[str, float | None] = {}
    ok = True
    for key in sorted(set(la) | set(lb)):
        x, y = la.get(key), lb.get(key)
        if x is None or y is None or isinstance(x, list) != isinstance(y, list):
            diffs[key] = None
            ok = False
            continue
        if isinstance(x, list):
            if len(x) != len(y):
                diffs[key] = None
                ok = False
                continue
            d = max((abs(p - q) for p, q in zip(x, y, strict=True)), default=0.0)
            scale = max((abs(p) for p in x), default=0.0)
        else:
            d, scale = abs(x - y), abs(x)
        diffs[key] = d
        if d > TOLERANCE * max(1.0, scale):
            ok = False
    return diffs, bool(diffs) and ok


class SimulationExecutor:
    """Runs config {"domain": str, "params": {...}} through the registered simulation_engine. Always simulated."""

    name = "simulation"

    def available(self) -> str | None:
        return None if registry.get_service(SERVICE_SIMULATION) is not None else "simulation_engine service is not registered"

    def __call__(self, experiment: dict[str, Any], config: dict[str, Any], seed: int,
                 check: Callable[[], None]) -> dict[str, Any]:
        svc = registry.get_service(SERVICE_SIMULATION)
        if svc is None:
            raise RuntimeError("simulation_engine service is not registered")
        domain = config.get("domain")
        if not isinstance(domain, str) or not domain:
            raise ValueError("simulation experiments need config.domain (str) and optional config.params (dict)")
        check()
        res = svc.simulate(domain, dict(config.get("params") or {}), seed)
        return {"results": {"summary": res.summary, "series": res.series}, "simulated": True,
                "code_ref": f"sim_domain:{domain}"}


def executor_unavailable_reason(name: str) -> str | None:
    """None when the executor can run now; else a plain reason."""
    if name == "manual":
        return "manual experiments have no executor: results are never recorded without a real computation"
    ex = registry.get_plugin(PLUGIN_EXPERIMENT_EXECUTOR, name)
    if ex is None:
        return f"experiment executor '{name}' is not registered (module absent or not configured)"
    avail = getattr(ex, "available", None)
    if callable(avail):
        return avail()
    return None
