"""Mathematics domains: numerical integration with known antiderivatives, seeded Monte Carlo estimate of pi."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P

# name -> (f, antiderivative F, description). Fixed whitelist: no user-supplied expressions are ever evaluated.
FUNCS: dict[str, tuple[Any, Any]] = {
    "sin": (np.sin, lambda x: -np.cos(x)),
    "cos": (np.cos, np.sin),
    "exp": (np.exp, np.exp),
    "x_squared": (lambda x: x**2, lambda x: x**3 / 3),
    "inverse_1_plus_x2": (lambda x: 1 / (1 + x**2), np.arctan),
}


def integrate(method: str, f: Any, a: float, b: float, n: int) -> float:
    h = (b - a) / n
    if method == "trapezoid":
        x = np.linspace(a, b, n + 1)
        y = f(x)
        return float(h * (y.sum() - 0.5 * (y[0] + y[-1])))
    if method == "midpoint":
        return float(h * f(a + h * (np.arange(n) + 0.5)).sum())
    x = np.linspace(a, b, n + 1)  # simpson, n even
    y = f(x)
    return float(h / 3 * (y[0] + y[-1] + 4 * y[1:-1:2].sum() + 2 * y[2:-1:2].sum()))


class Integration(Domain):
    name = "math.integration"
    label = "Numerical integration"
    category = "mathematics"
    parameters = [
        P("function", "str", "sin", "Integrand (fixed whitelist; no expressions are evaluated)",
          choices=tuple(FUNCS)),
        P("a", "float", 0.0, "Lower limit", min=-50, max=50),
        P("b", "float", 3.141592653589793, "Upper limit", min=-50, max=50),
        P("method", "str", "simpson", "Quadrature rule", choices=("simpson", "trapezoid", "midpoint")),
        P("n", "int", 64, "Number of subintervals (even for simpson)", min=2, max=1_000_000),
    ]
    assumptions = (
        "Composite quadrature on a uniform grid in IEEE double precision for smooth integrands from a fixed whitelist. "
        "The exact value comes from the closed-form antiderivative. Truncation error dominates; roundoff is ignored. "
        "Seed is unused (deterministic)."
    )
    analytic_checks = [
        "integral of sin over [0, pi] = 2 (error < 1e-6 with simpson n=64)",
        "trapezoid error shrinks ~4x per doubling of n (order 2); simpson ~16x (order 4)",
    ]

    def _check(self, p: dict[str, Any]) -> None:
        if not p["a"] < p["b"]:
            raise ValueError("a must be < b")
        if p["method"] == "simpson" and p["n"] % 2:
            raise ValueError("n must be even for simpson")

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        f, F = FUNCS[p["function"]]
        exact = float(F(p["b"]) - F(p["a"]))
        value = integrate(p["method"], f, p["a"], p["b"], p["n"])
        rows, n, prev = [], 2, None
        while n <= min(p["n"], 4096):
            v = integrate(p["method"], f, p["a"], p["b"], n)
            err = abs(v - exact)
            rows.append({"n": n, "value": v, "abs_error": err, "error_ratio_vs_previous": (prev / err) if prev and err > 0 else None})
            prev, n = err, n * 2
        return SimDomainResult(summary={"value": value, "exact": exact, "abs_error": abs(value - exact), "n": p["n"],
                                        "method": p["method"], "function": p["function"]},
                               tables={"convergence": rows})


class MonteCarloPi(Domain):
    name = "math.monte_carlo_pi"
    label = "Monte Carlo estimate of pi"
    category = "mathematics"
    parameters = [
        P("n_samples", "int", 100_000, "Number of uniform points in the unit square", min=10, max=5_000_000),
    ]
    assumptions = (
        "Points are drawn uniformly from [0,1)^2 with numpy's PCG64 generator seeded by the run seed (same seed => same "
        "result); pi is estimated as 4 * (fraction inside the quarter disc). The reported standard error is the binomial "
        "one, 4*sqrt(p(1-p)/n). This is a statistical estimate, not an exact value."
    )
    analytic_checks = [
        "estimate within 4 standard errors of math.pi (fixed seeds)",
        "standard error scales as 1/sqrt(n)",
        "same seed reproduces the identical estimate",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        n = p["n_samples"]
        rng = np.random.default_rng(seed)
        pts = rng.random((n, 2))
        inside = (pts[:, 0] ** 2 + pts[:, 1] ** 2) < 1.0
        frac = float(inside.mean())
        est = 4 * frac
        se = 4 * math.sqrt(frac * (1 - frac) / n)
        k = max(1, n // 100)
        cum = np.cumsum(inside)[k - 1::k]
        running = (4 * cum / (np.arange(1, len(cum) + 1) * k)).tolist()
        return SimDomainResult(
            summary={"estimate": est, "std_error": se, "true_pi": math.pi, "abs_error": abs(est - math.pi),
                     "errors_in_se": abs(est - math.pi) / se if se > 0 else None, "n_samples": n, "seed": seed},
            series={"running_estimate": running})
