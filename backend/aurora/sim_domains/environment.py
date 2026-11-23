"""Environment: logistic population growth with proportional harvesting (analytic solution available)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P


class Population(Domain):
    name = "environment.population"
    label = "Logistic population growth"
    category = "environment"
    parameters = [
        P("r", "float", 0.5, "Intrinsic growth rate", min=0, max=10, unit="1/time"),
        P("carrying_capacity", "float", 1000.0, "Carrying capacity K", min=1e-6, max=1e12, unit="individuals"),
        P("n0", "float", 10.0, "Initial population", min=1e-9, max=1e12, unit="individuals"),
        P("harvest_rate", "float", 0.0, "Proportional harvesting/mortality rate h (dN/dt includes -h N)", min=0, max=10, unit="1/time"),
        P("t_end", "float", 30.0, "Simulated time", min=0.1, max=10000, unit="time"),
        P("n_points", "int", 200, "Samples in the output series", min=10, max=2000),
    ]
    assumptions = (
        "Single closed population, continuous deterministic dynamics dN/dt = r N (1 - N/K) - h N: no age structure, "
        "spatial structure, stochasticity, delays or environmental change; K, r, h constant. Population is a continuous "
        "density (no integer individuals). Calibrate against real data before any inference. Seed is unused."
    )
    analytic_checks = [
        "h=0: N(t) = K / (1 + ((K - N0)/N0) exp(-r t))",
        "general: with a=r-h, b=r/K, N(t) = a N0 e^{at} / (a + b N0 (e^{at}-1)); a=0: N0/(1+b N0 t)",
        "long-run equilibrium K (1 - h/r) when h < r, extinction otherwise",
    ]

    @staticmethod
    def analytic(p: dict[str, Any], t: np.ndarray) -> np.ndarray:
        a, b, n0 = p["r"] - p["harvest_rate"], p["r"] / p["carrying_capacity"], p["n0"]
        if abs(a) < 1e-12:
            return n0 / (1 + b * n0 * t)
        e = np.exp(a * t)
        return a * n0 * e / (a + b * n0 * (e - 1))

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        r, k, h = p["r"], p["carrying_capacity"], p["harvest_rate"]
        sol = solve_ivp(lambda _t, y: [r * y[0] * (1 - y[0] / k) - h * y[0]], (0, p["t_end"]), [p["n0"]],
                        method="DOP853", rtol=1e-10, atol=1e-12, dense_output=True)
        ts = np.linspace(0, p["t_end"], p["n_points"])
        n = sol.sol(ts)[0]
        exact = self.analytic(p, ts)
        eq = k * (1 - h / r) if r > 0 and h < r else 0.0
        return SimDomainResult(
            summary={"final_population": float(n[-1]), "equilibrium": eq, "extinction_expected": eq == 0.0,
                     "max_abs_error_vs_analytic": float(np.max(np.abs(n - exact))),
                     "max_relative_error_vs_analytic": float(np.max(np.abs(n - exact) / np.maximum(np.abs(exact), 1e-300))),
                     "peak_growth_rate": float(np.max(r * n * (1 - n / k) - h * n)),
                     "doubling_time_initial": math.log(2) / (r - h) if r > h else None},
            series={"t": ts.tolist(), "population": n.tolist()})
