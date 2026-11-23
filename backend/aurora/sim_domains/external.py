"""External physics engines. Neither MuJoCo nor Isaac Sim has an adapter in this build: both are reported unavailable
(never silently substituted by another model)."""

from __future__ import annotations

import importlib.util
from typing import Any

from ..contracts.common import Availability
from ..contracts.sim_core import SimDomainResult
from .base import Domain


class _External(Domain):
    category = "physics"
    parameters: list = []
    availability = Availability.unavailable
    module: str

    def run(self, params: dict[str, Any], seed: int) -> SimDomainResult:
        raise RuntimeError(f"{self.label} is unavailable: {self.detail}")

    @property
    def assumptions(self) -> str:  # type: ignore[override]
        return f"None: {self.label} is not available; no simulation is performed and no results are produced."


class MuJoCo(_External):
    name = "physics.mujoco"
    label = "MuJoCo rigid-body engine"
    module = "mujoco"
    analytic_checks: list[str] = []

    @property
    def detail(self) -> str:  # type: ignore[override]
        found = importlib.util.find_spec("mujoco") is not None
        return ("The mujoco package " + ("is importable but no adapter is implemented in Aurora" if found
                                         else "is not installed") + "; unavailable.")


class Isaac(_External):
    name = "physics.isaac"
    label = "NVIDIA Isaac Sim"
    module = "isaacsim"
    analytic_checks: list[str] = []
    detail = "Requires an NVIDIA GPU and Isaac Sim runtime; no adapter is implemented in Aurora; unavailable."
