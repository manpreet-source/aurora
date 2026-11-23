"""Logistics: M/M/c queue by seeded discrete-event simulation, compared with Erlang-C closed forms."""

from __future__ import annotations

import heapq
import math
from typing import Any

import numpy as np

from ..contracts.sim_core import SimDomainResult
from .base import Domain, P


def erlang_c(arrival_rate: float, service_rate: float, servers: int) -> dict[str, float] | None:
    """Steady-state M/M/c metrics; None when rho >= 1 (no steady state)."""
    a = arrival_rate / service_rate
    rho = a / servers
    if rho >= 1:
        return None
    top = a**servers / math.factorial(servers) / (1 - rho)
    p_wait = top / (sum(a**k / math.factorial(k) for k in range(servers)) + top)
    wq = p_wait / (servers * service_rate - arrival_rate)
    return {"rho": rho, "prob_wait": p_wait, "mean_wait": wq, "mean_queue_length": arrival_rate * wq,
            "mean_system_time": wq + 1 / service_rate, "mean_in_system": arrival_rate * (wq + 1 / service_rate)}


class MMCQueue(Domain):
    name = "logistics.queue"
    label = "M/M/c queue (discrete-event)"
    category = "logistics"
    parameters = [
        P("arrival_rate", "float", 0.8, "Poisson arrival rate lambda", min=1e-6, max=1e6, unit="1/time"),
        P("service_rate", "float", 1.0, "Exponential service rate mu per server", min=1e-6, max=1e6, unit="1/time"),
        P("servers", "int", 1, "Number of identical servers c", min=1, max=50),
        P("n_customers", "int", 50_000, "Customers simulated", min=100, max=500_000),
        P("warmup_fraction", "float", 0.1, "Initial fraction of customers excluded from the statistics", min=0, max=0.9),
    ]
    assumptions = (
        "Single FIFO queue, Poisson arrivals (rate lambda), i.i.d. exponential service (rate mu per server), c identical "
        "servers, infinite waiting room, no balking/reneging/breakdowns. Starts empty; the warm-up fraction is dropped to "
        "reduce initial-transient bias. Randomness: numpy PCG64 seeded by the run seed. Closed-form Erlang-C values are "
        "given only when rho = lambda/(c mu) < 1; for rho >= 1 no steady state exists and the simulated waits keep "
        "growing with n_customers. Simulated values are sample estimates with sampling error."
    )
    analytic_checks = [
        "M/M/1: Wq = rho / (mu - lambda); W = 1/(mu - lambda)",
        "M/M/2, lambda=1, mu=1: P(wait) = 1/3 (Erlang C)",
        "simulated mean wait / P(wait) within sampling tolerance of Erlang C for rho < 1",
        "same seed reproduces identical statistics",
    ]

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        lam, mu, c, n = p["arrival_rate"], p["service_rate"], p["servers"], p["n_customers"]
        rng = np.random.default_rng(seed)
        arrivals = np.cumsum(rng.exponential(1 / lam, n))
        service = rng.exponential(1 / mu, n)
        free = [0.0] * c
        heapq.heapify(free)
        wait = np.empty(n)
        depart = np.empty(n)
        for i in range(n):
            start = max(arrivals[i], free[0])
            wait[i] = start - arrivals[i]
            depart[i] = start + service[i]
            heapq.heapreplace(free, depart[i])
        w0 = int(n * p["warmup_fraction"])
        w, s = wait[w0:], service[w0:]
        horizon = float(depart.max() - arrivals[0])
        k = max(1, len(w) // 100)
        running = (np.cumsum(w)[k - 1::k] / (np.arange(1, len(np.cumsum(w)[k - 1::k]) + 1) * k)).tolist()
        theo = erlang_c(lam, mu, c)
        summary: dict[str, Any] = {
            "rho": lam / (c * mu), "mean_wait": float(w.mean()), "mean_system_time": float((w + s).mean()),
            "prob_wait": float((w > 1e-12).mean()), "max_wait": float(w.max()),
            "p95_wait": float(np.quantile(w, 0.95)), "observed_utilization": float(service.sum() / (c * horizon)),
            "n_measured": int(len(w)), "steady_state_exists": theo is not None,
            "analytic": theo,
        }
        if theo is None:
            summary["note"] = "rho >= 1: no steady state; waits grow with run length and no closed form applies"
        return SimDomainResult(summary=summary, series={"running_mean_wait": running})
