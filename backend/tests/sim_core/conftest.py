"""Local stub sim domains (test-only; NOT the real sim_domains plugins)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from aurora.config import Settings
from aurora.contracts.common import Availability
from aurora.contracts.sim_core import DomainParam, SimDomainOut, SimDomainResult
from aurora.registry import register_plugin, unregister_plugin


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """File-backed SQLite: async task runs use worker threads, which an in-memory SQLite DB cannot share."""
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'sim.db'}", data_dir=tmp_path / "data",
                    secret_key="test-secret-key-0123456789-abcdefghijklmnop", log_level="WARNING", strict_modules=False)


ASSUME = "Test model: ignores everything except a Gaussian random walk; step noise i.i.d."
VALID = "Checked: mean of final positions over many seeds approaches 0 (analytic expectation)."


class WalkDomain:
    name = "test.walk"

    def describe(self) -> SimDomainOut:
        return SimDomainOut(name=self.name, label="Walk", category="test", availability=Availability.simulation,
                            parameters=[DomainParam(name="steps", type="int", default=50, min=1, max=1000),
                                        DomainParam(name="sd", type="float", default=1.0, min=0, max=10)],
                            assumptions=ASSUME, analytic_checks=["E[X_n]=0"])

    def validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        steps, sd = int(params.get("steps", 50)), float(params.get("sd", 1.0))
        if not 1 <= steps <= 1000:
            raise ValueError("steps out of range 1..1000")
        if not 0 <= sd <= 10:
            raise ValueError("sd out of range 0..10")
        return {"steps": steps, "sd": sd}

    def run(self, params: dict[str, Any], seed: int) -> SimDomainResult:
        rng = np.random.default_rng(seed)
        x = np.cumsum(rng.normal(0, params["sd"], params["steps"]))
        return SimDomainResult(summary={"final": float(x[-1]), "max": float(x.max()), "label": "=evil"},
                               series={"x": x.tolist(), "t": list(range(params["steps"]))},
                               tables={"top": [{"i": 0, "note": "@cmd", "v": float(x.max())}]})


class BoomDomain(WalkDomain):
    name = "test.boom"

    def run(self, params: dict[str, Any], seed: int) -> SimDomainResult:
        return SimDomainResult(summary={"bad": float("nan")})


class DownDomain(WalkDomain):
    name = "test.down"

    def describe(self) -> SimDomainOut:
        d = super().describe()
        d.name, d.availability = self.name, Availability.unavailable
        return d


@pytest.fixture(autouse=True)
def stub_domains() -> Iterator[None]:
    ds = [WalkDomain(), BoomDomain(), DownDomain()]
    for d in ds:
        register_plugin("sim_domain", d.name, d)
    yield
    for d in ds:
        unregister_plugin("sim_domain", d.name)


def scenario_body(domain: str = "test.walk", **over: Any) -> dict[str, Any]:
    b = {"name": "walk A", "domain": domain, "parameters": {"steps": 20, "sd": 2.0}, "assumptions": ASSUME,
         "validation_notes": VALID}
    b.update(over)
    return b
