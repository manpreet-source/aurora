"""Public service surface of sim_core for other modules (layering rule: import `aurora.sim_core.service` only)."""

from __future__ import annotations

from .engine import get_scenario

__all__ = ["get_scenario"]
