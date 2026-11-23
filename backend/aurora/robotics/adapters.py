"""Robotics adapters. `simulated_arm` is a planar 2-link arm model (pure computation, no hardware). Real adapters
(ros2, serial) are declared so they are visible, and ALWAYS report unavailable: no SDK/hardware is wired here."""

from __future__ import annotations

import copy
import math
from typing import Any

from ..contracts.common import Availability
from ..contracts.protocols import SERVICE_SIMULATION
from ..errors import Unavailable
from ..registry import get_service

SIM_LABEL = "SIMULATION: a computed model of a robot arm; no physical hardware moved."
L1, L2 = 0.4, 0.3  # link lengths (m)
DEFAULT_LIMITS: dict[str, Any] = {
    "joint_range_deg": [-170.0, 170.0], "max_joint_step_deg": 90.0,
    "workspace": {"x": [-0.7, 0.7], "y": [0.0, 0.7]},
}
_LIMIT_KEYS = set(DEFAULT_LIMITS)


def _num(v: Any, name: str) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return float(v)


def _pair(v: Any, name: str) -> list[float]:
    if not isinstance(v, list | tuple) or len(v) != 2:
        raise ValueError(f"{name} must be [min, max]")
    lo, hi = _num(v[0], name), _num(v[1], name)
    if lo >= hi:
        raise ValueError(f"{name} min must be < max")
    return [lo, hi]


def _fk(a: float, b: float) -> tuple[float, float]:
    ta, tb = math.radians(a), math.radians(a + b)
    return L1 * math.cos(ta) + L2 * math.cos(tb), L1 * math.sin(ta) + L2 * math.sin(tb)


def _pos(state: dict[str, Any]) -> dict[str, float]:
    x, y = _fk(*state["joints_deg"])
    return {"x": round(x, 6), "y": round(y, 6)}


class SimulatedArm:
    name = "simulated_arm"
    kind = "simulated"
    supported_actions = ("move_joint", "move_to", "gripper", "release", "stop", "resume")
    description = "Planar 2-link arm model with gripper. Executes in simulation only."

    def availability(self) -> Availability:
        return Availability.simulation

    def validate_limits(self, limits: dict[str, Any]) -> dict[str, Any]:
        unknown = set(limits) - _LIMIT_KEYS
        if unknown:
            raise ValueError(f"unknown limit keys: {sorted(unknown)}")
        out = copy.deepcopy(DEFAULT_LIMITS)
        if "joint_range_deg" in limits:
            out["joint_range_deg"] = _pair(limits["joint_range_deg"], "joint_range_deg")
        if "max_joint_step_deg" in limits:
            s = _num(limits["max_joint_step_deg"], "max_joint_step_deg")
            if not 0 < s <= 360:
                raise ValueError("max_joint_step_deg must be in (0, 360]")
            out["max_joint_step_deg"] = s
        if "workspace" in limits:
            w = limits["workspace"]
            if not isinstance(w, dict) or set(w) != {"x", "y"}:
                raise ValueError("workspace must be {x:[min,max], y:[min,max]}")
            out["workspace"] = {"x": _pair(w["x"], "workspace.x"), "y": _pair(w["y"], "workspace.y")}
        return out

    def connect(self, connection: dict[str, Any]) -> dict[str, Any]:
        st: dict[str, Any] = {"joints_deg": [0.0, 0.0], "gripper": "open", "holding": False, "stopped": False,
                              "link_lengths_m": [L1, L2], "simulated": True, "label": SIM_LABEL}
        st["end_effector"] = _pos(st)
        return st

    def get_state(self, state: dict[str, Any]) -> dict[str, Any]:
        return {**state, "simulated": True, "label": SIM_LABEL}

    def check(self, state: dict[str, Any], action: str, params: dict[str, Any], limits: dict[str, Any]) -> None:
        """Pure validation against profile limits (used BEFORE any approval is requested). Raises ValueError."""
        lim = self.validate_limits(limits)
        if action not in self.supported_actions:
            raise ValueError(f"unsupported action '{action}'")
        allowed = {"move_joint": {"joint", "angle_deg"}, "move_to": {"x", "y"}, "gripper": {"state"}}.get(action, set())
        if set(params) - allowed:
            raise ValueError(f"unexpected params for {action}: {sorted(set(params) - allowed)}")
        lo, hi = lim["joint_range_deg"]
        if state.get("stopped") and action in ("move_joint", "move_to"):
            raise ValueError("arm is stopped; issue 'resume' first")
        if action == "move_joint":
            j = params.get("joint")
            if j not in (0, 1) or isinstance(j, bool):
                raise ValueError("joint must be 0 or 1")
            ang = _num(params.get("angle_deg"), "angle_deg")
            if not lo <= ang <= hi:
                raise ValueError(f"angle_deg {ang} outside joint range [{lo}, {hi}]")
            if abs(ang - state["joints_deg"][j]) > lim["max_joint_step_deg"]:
                raise ValueError("joint step exceeds max_joint_step_deg")
            new = list(state["joints_deg"])
            new[j] = ang
            self._check_ws(_fk(*new), lim)
        elif action == "move_to":
            self._ik(_num(params.get("x"), "x"), _num(params.get("y"), "y"), state, lim)
        elif action == "gripper" and params.get("state") not in ("open", "closed"):
            raise ValueError("state must be 'open' or 'closed'")

    @staticmethod
    def _check_ws(p: tuple[float, float], lim: dict[str, Any]) -> None:
        (x0, x1), (y0, y1) = lim["workspace"]["x"], lim["workspace"]["y"]
        if not (x0 - 1e-9 <= p[0] <= x1 + 1e-9 and y0 - 1e-9 <= p[1] <= y1 + 1e-9):
            raise ValueError("target outside workspace bounds")

    def _ik(self, x: float, y: float, state: dict[str, Any], lim: dict[str, Any]) -> list[float]:
        self._check_ws((x, y), lim)
        c2 = (x * x + y * y - L1 * L1 - L2 * L2) / (2 * L1 * L2)
        if abs(c2) > 1 + 1e-9:
            raise ValueError("target unreachable by the arm")
        c2 = max(-1.0, min(1.0, c2))
        best: list[float] | None = None
        for sign in (1.0, -1.0):  # elbow solutions; choose closest valid
            b = sign * math.acos(c2)
            a = math.atan2(y, x) - math.atan2(L2 * math.sin(b), L1 + L2 * math.cos(b))
            cand = [math.degrees(a), math.degrees(b)]
            cand = [((v + 180) % 360) - 180 for v in cand]
            lo, hi = lim["joint_range_deg"]
            if not all(lo <= v <= hi for v in cand):
                continue
            if max(abs(c - s) for c, s in zip(cand, state["joints_deg"], strict=True)) > lim["max_joint_step_deg"]:
                continue
            if best is None or sum(abs(c - s) for c, s in zip(cand, state["joints_deg"], strict=True)) < sum(
                    abs(c - s) for c, s in zip(best, state["joints_deg"], strict=True)):
                best = cand
        if best is None:
            raise ValueError("no joint solution within joint range / step limits")
        return best

    def execute(self, state: dict[str, Any], action: str, params: dict[str, Any],
                limits: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        st = copy.deepcopy(state)
        lim = self.validate_limits(limits)
        res: dict[str, Any] = {"simulated": True, "label": SIM_LABEL, "action": action}
        if action == "stop":
            st["stopped"] = True
            res["note"] = "simulated arm halted; motion commands rejected until resume"
        elif action == "resume":
            st["stopped"] = False
        else:
            self.check(st, action, params, lim)
            if action == "move_joint":
                before = list(st["joints_deg"])
                st["joints_deg"][params["joint"]] = float(params["angle_deg"])
                res["joints_before_deg"] = before
            elif action == "move_to":
                before = list(st["joints_deg"])
                st["joints_deg"] = [round(v, 6) for v in self._ik(float(params["x"]), float(params["y"]), st, lim)]
                res["joints_before_deg"] = before
            elif action == "gripper":
                st["gripper"] = params["state"]
                st["holding"] = params["state"] == "closed"
            elif action == "release":
                st["gripper"] = "open"
                if st["holding"]:
                    res["drop"] = self._drop(_pos(st)["y"])
                st["holding"] = False
        st["end_effector"] = _pos(st)
        res["end_effector"] = st["end_effector"]
        return st, res

    @staticmethod
    def _drop(height: float) -> dict[str, Any]:
        eng = get_service(SERVICE_SIMULATION)
        if eng is None:
            return {"availability": "unavailable", "detail": "simulation_engine not registered; drop not computed"}
        r = eng.simulate("physics.projectile", {"speed": 0.0, "angle_deg": 0.0, "height0": max(height, 0.0)})
        return {"engine": "sim_core:physics.projectile", "fall_time_s": r.summary.get("time_of_flight"),
                "impact_speed_mps": r.summary.get("impact_speed")}


class UnavailableAdapter:
    """Declared real-hardware adapter. Never connects; never executes."""

    kind = "real"
    supported_actions: tuple[str, ...] = ("move_joint", "move_to", "gripper", "stop")

    def __init__(self, name: str, description: str, detail: str) -> None:
        self.name, self.description, self.detail = name, description, detail

    def availability(self) -> Availability:
        return Availability.unavailable

    def connect(self, connection: dict[str, Any]) -> dict[str, Any]:
        raise Unavailable(f"adapter '{self.name}' is unavailable: {self.detail}")

    def get_state(self, state: dict[str, Any]) -> dict[str, Any]:
        raise Unavailable(f"adapter '{self.name}' is unavailable: {self.detail}")

    def execute(self, state: dict[str, Any], action: str, params: dict[str, Any],
                limits: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        raise Unavailable(f"adapter '{self.name}' is unavailable: {self.detail}")


def builtin_adapters() -> list[Any]:
    return [
        SimulatedArm(),
        UnavailableAdapter("ros2", "ROS 2 bridge to a physical robot", "no ROS 2 runtime or robot is configured here"),
        UnavailableAdapter("serial", "Serial/USB motor controller", "no serial hardware driver is wired here"),
    ]
