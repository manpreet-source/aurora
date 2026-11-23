"""Physics domains: projectile (optional quadratic drag) and nonlinear pendulum, integrated with scipy `solve_ivp`."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp
from scipy.special import ellipk

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P


class Projectile(Domain):
    name = "physics.projectile"
    label = "Projectile motion"
    category = "physics"
    parameters = [
        P("speed", "float", 20.0, "Launch speed", min=0, max=1e4, unit="m/s"),
        P("angle_deg", "float", 45.0, "Launch angle above horizontal", min=0, max=90, unit="deg"),
        P("height0", "float", 0.0, "Initial height above the ground plane", min=0, max=1e5, unit="m"),
        P("g", "float", 9.81, "Gravitational acceleration", min=0.01, max=100, unit="m/s^2"),
        P("drag_coeff", "float", 0.0, "Quadratic drag constant c in a = -c|v|v (0 = vacuum)", min=0, max=10, unit="1/m"),
        P("n_points", "int", 200, "Number of samples in the output series", min=10, max=2000),
    ]
    assumptions = (
        "Point mass in a uniform gravitational field over a flat ground plane (y=0); no wind, spin, Magnus force or "
        "Earth rotation. Drag (if drag_coeff>0) is quadratic, a=-c|v|v with constant c. Flight ends at the first "
        "downward crossing of y=0. Integrated with solve_ivp (DOP853, rtol=1e-10, atol=1e-12)."
    )
    analytic_checks = [
        "drag_coeff=0, height0=0: range = v^2 sin(2 theta) / g",
        "drag_coeff=0: time of flight = (v sin t + sqrt((v sin t)^2 + 2 g h0)) / g",
        "drag_coeff=0: max height = h0 + (v sin t)^2 / (2 g)",
        "drag_coeff>0: range is strictly smaller than the vacuum range",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        th = math.radians(p["angle_deg"])
        vx0, vy0, h0, g, c = p["speed"] * math.cos(th), p["speed"] * math.sin(th), p["height0"], p["g"], p["drag_coeff"]
        # closed form (vacuum) reference
        t_vac = (vy0 + math.sqrt(vy0 * vy0 + 2 * g * h0)) / g
        analytic = {"time_of_flight": t_vac, "range": vx0 * t_vac, "max_height": h0 + vy0 * vy0 / (2 * g)}
        if t_vac <= 0:  # starts on the ground without upward velocity
            n = p["n_points"]
            return SimDomainResult(summary={"time_of_flight": 0.0, "range": 0.0, "max_height": h0, "impact_speed": p["speed"],
                                            "analytic_vacuum": analytic, "drag_coeff": c},
                                   series={"t": [0.0] * n, "x": [0.0] * n, "y": [h0] * n, "vx": [vx0] * n, "vy": [vy0] * n})

        def rhs(_t: float, s: np.ndarray) -> list[float]:
            sp = math.hypot(s[2], s[3])
            return [s[2], s[3], -c * sp * s[2], -g - c * sp * s[3]]

        def hit(_t: float, s: np.ndarray) -> float:
            return s[1]

        hit.terminal = True  # type: ignore[attr-defined]
        hit.direction = -1  # type: ignore[attr-defined]
        sol = solve_ivp(rhs, (0.0, 20 * t_vac + 10), [0.0, h0, vx0, vy0], method="DOP853", rtol=1e-10, atol=1e-12,
                        events=hit, dense_output=True)
        if len(sol.t_events[0]) == 0:
            raise ValueError("projectile did not reach the ground within the integration horizon")
        tf = float(sol.t_events[0][0])
        ts = np.linspace(0.0, tf, p["n_points"])
        y = sol.sol(ts)
        end = sol.y_events[0][0]
        peak = float(np.max(sol.sol(np.linspace(0.0, tf, 20001))[1]))  # fine grid: apex is not on the output grid
        return SimDomainResult(
            summary={"time_of_flight": tf, "range": float(end[0]), "max_height": peak,
                     "impact_speed": float(math.hypot(end[2], end[3])), "drag_coeff": c,
                     "analytic_vacuum": analytic,
                     "range_vs_vacuum_ratio": float(end[0] / analytic["range"]) if analytic["range"] > 0 else None},
            series={"t": ts.tolist(), "x": y[0].tolist(), "y": y[1].tolist(), "vx": y[2].tolist(), "vy": y[3].tolist()})


class Pendulum(Domain):
    name = "physics.pendulum"
    label = "Nonlinear pendulum"
    category = "physics"
    parameters = [
        P("theta0_deg", "float", 30.0, "Initial angle from vertical (released at rest)", min=0, max=175, unit="deg"),
        P("length", "float", 1.0, "Pendulum length", min=0.01, max=1000, unit="m"),
        P("g", "float", 9.81, "Gravitational acceleration", min=0.01, max=100, unit="m/s^2"),
        P("damping", "float", 0.0, "Linear viscous damping coefficient c in theta'' = -(g/L) sin(theta) - c theta'",
          min=0, max=50, unit="1/s"),
        P("t_end", "float", 10.0, "Simulated duration", min=0.1, max=1000, unit="s"),
        P("n_points", "int", 500, "Number of samples in the output series", min=10, max=2000),
    ]
    assumptions = (
        "Ideal simple pendulum: point mass on a massless rigid rod, frictionless pivot, uniform gravity, full nonlinear "
        "equation theta'' = -(g/L) sin(theta) - c theta' (no small-angle approximation). Released from rest. Integrated "
        "with solve_ivp (DOP853, rtol=1e-11, atol=1e-13). Energy is per unit mass: E = 0.5 L^2 omega^2 + g L (1-cos theta)."
    )
    analytic_checks = [
        "damping=0: exact period T = 4 sqrt(L/g) K(sin^2(theta0/2)) (complete elliptic integral) vs measured period",
        "small angle: T -> 2 pi sqrt(L/g)",
        "damping=0: relative energy drift stays below 1e-6",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        th0, L, g, c, te = math.radians(p["theta0_deg"]), p["length"], p["g"], p["damping"], p["t_end"]
        w2 = g / L

        def rhs(_t: float, s: np.ndarray) -> list[float]:
            return [s[1], -w2 * math.sin(s[0]) - c * s[1]]

        def cross(_t: float, s: np.ndarray) -> float:
            return s[0]

        cross.direction = -1  # type: ignore[attr-defined]
        sol = solve_ivp(rhs, (0.0, te), [th0, 0.0], method="DOP853", rtol=1e-11, atol=1e-13, events=cross, dense_output=True)
        ts = np.linspace(0.0, te, p["n_points"])
        th, om = sol.sol(ts)
        energy = 0.5 * L * L * om**2 + g * L * (1 - np.cos(th))
        e0 = g * L * (1 - math.cos(th0))
        drift = float(np.max(np.abs(energy - e0)) / e0) if e0 > 0 else 0.0
        crossings = sol.t_events[0]
        measured = float(crossings[1] - crossings[0]) if len(crossings) >= 2 else None
        t_small = 2 * math.pi * math.sqrt(L / g)
        t_exact = 4 * math.sqrt(L / g) * float(ellipk(math.sin(th0 / 2) ** 2))
        return SimDomainResult(
            summary={"period_small_angle": t_small, "period_exact_undamped": t_exact, "period_measured": measured,
                     "max_relative_energy_drift": drift, "damping": c,
                     "energy_drift_meaningful": c == 0, "crossings_found": int(len(crossings))},
            series={"t": ts.tolist(), "theta": th.tolist(), "omega": om.tolist(), "energy": energy.tolist()})
