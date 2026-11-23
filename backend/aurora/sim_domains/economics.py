"""Economics domains: compound growth with contributions, linear market equilibrium with price adjustment."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P


class CompoundGrowth(Domain):
    name = "economics.compound_growth"
    label = "Compound growth with contributions"
    category = "economics"
    parameters = [
        P("principal", "float", 1000.0, "Starting balance", min=0, max=1e12, unit="currency"),
        P("annual_rate", "float", 0.05, "Nominal annual rate (fraction; may be negative)", min=-0.5, max=1.0),
        P("years", "float", 10.0, "Horizon in years", min=0.1, max=100),
        P("periods_per_year", "int", 12, "Compounding periods per year", min=1, max=365),
        P("contribution", "float", 0.0, "Contribution added at the END of every period", min=0, max=1e9, unit="currency"),
        P("inflation_rate", "float", 0.0, "Constant annual inflation used for the real-value figure", min=-0.2, max=1.0),
    ]
    assumptions = (
        "Constant nominal rate, fixed compounding periods, contributions at period end, no taxes, fees, defaults or "
        "stochastic returns. Horizon is rounded to whole periods. Real value deflates by a constant inflation rate. "
        "This is arithmetic on stated inputs, not a forecast. Seed is unused (deterministic)."
    )
    analytic_checks = [
        "no contributions: balance = P (1+i)^n",
        "with contributions: balance = P (1+i)^n + C ((1+i)^n - 1)/i  (i = rate/periods)",
        "zero rate: balance = P + C n",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        m = p["periods_per_year"]
        n = max(1, round(p["years"] * m))
        i = p["annual_rate"] / m
        bal = p["principal"]
        series = [bal]
        for _ in range(n):
            bal = bal * (1 + i) + p["contribution"]
            series.append(bal)
        growth = (1 + i) ** n
        closed = p["principal"] * growth + (p["contribution"] * (growth - 1) / i if i != 0 else p["contribution"] * n)
        contributed = p["principal"] + p["contribution"] * n
        real = bal / (1 + p["inflation_rate"]) ** (n / m)
        return SimDomainResult(
            summary={"final_balance": bal, "closed_form_balance": closed, "abs_diff_vs_closed_form": abs(bal - closed),
                     "total_contributed": contributed, "interest_earned": bal - contributed, "periods": n,
                     "real_final_balance": real},
            series={"balance": series})


class MarketEquilibrium(Domain):
    name = "economics.market_equilibrium"
    label = "Linear market equilibrium and price adjustment"
    category = "economics"
    parameters = [
        P("demand_intercept", "float", 100.0, "a in Qd = a - b P", min=0, max=1e9, unit="units"),
        P("demand_slope", "float", 2.0, "b > 0 in Qd = a - b P", min=1e-6, max=1e6),
        P("supply_intercept", "float", 10.0, "c in Qs = c + d P", min=-1e9, max=1e9, unit="units"),
        P("supply_slope", "float", 3.0, "d > 0 in Qs = c + d P", min=1e-6, max=1e6),
        P("initial_price", "float", 5.0, "Starting price", min=0, max=1e9),
        P("adjustment_speed", "float", 0.1, "lambda in dP/dt = lambda (Qd - Qs)", min=1e-6, max=100),
        P("t_end", "float", 50.0, "Simulated time", min=0.1, max=10000),
        P("n_points", "int", 200, "Samples in the output series", min=10, max=2000),
    ]
    assumptions = (
        "Single market with linear demand Qd = a - bP and linear supply Qs = c + dP, price adjusting continuously in "
        "proportion to excess demand (Walrasian tatonnement). No stochastic shocks, inventories, taxes or strategic "
        "agents. Prices are not forced non-negative: `positive_equilibrium` says whether P*,Q* > 0. Seed is unused."
    )
    analytic_checks = [
        "equilibrium price P* = (a - c)/(b + d), quantity Q* = a - b P*",
        "price path P(t) = P* + (P0 - P*) exp(-lambda (b + d) t) vs the solve_ivp trajectory",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        a, b, c, d, lam, p0 = (p["demand_intercept"], p["demand_slope"], p["supply_intercept"], p["supply_slope"],
                               p["adjustment_speed"], p["initial_price"])
        ps = (a - c) / (b + d)
        qs = a - b * ps
        sol = solve_ivp(lambda _t, y: [lam * ((a - b * y[0]) - (c + d * y[0]))], (0, p["t_end"]), [p0],
                        method="DOP853", rtol=1e-11, atol=1e-13, dense_output=True)
        ts = np.linspace(0, p["t_end"], p["n_points"])
        price = sol.sol(ts)[0]
        exact = ps + (p0 - ps) * np.exp(-lam * (b + d) * ts)
        return SimDomainResult(
            summary={"equilibrium_price": ps, "equilibrium_quantity": qs, "positive_equilibrium": bool(ps > 0 and qs > 0),
                     "final_price": float(price[-1]), "max_abs_error_vs_analytic_path": float(np.max(np.abs(price - exact))),
                     "time_constant": 1 / (lam * (b + d)), "converged": bool(abs(price[-1] - ps) < 1e-3 * max(1.0, abs(ps)))},
            series={"t": ts.tolist(), "price": price.tolist(), "excess_demand": ((a - b * price) - (c + d * price)).tolist()})

