"""Shared plumbing for domain plugins: declarative parameters, strict validation, `describe()`."""

from __future__ import annotations

import math
from typing import Any

from ..contracts.common import Availability
from ..contracts.sim_core import DomainParam, SimDomainOut, SimDomainResult

MAX_POINTS = 2000


def P(name: str, type_: str, default: Any, description: str, *, min: float | None = None, max: float | None = None,  # noqa: A002
      unit: str | None = None, choices: tuple[str, ...] | None = None) -> DomainParam:
    desc = description + (f" One of: {', '.join(choices)}." if choices else "")
    return DomainParam(name=name, type=type_, default=default, min=min, max=max, unit=unit, description=desc)


def _choices(p: DomainParam) -> list[str]:
    marker = " One of: "
    return p.description.split(marker, 1)[1].rstrip(".").split(", ") if marker in p.description else []


def _num(name: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ValueError(f"{name} must be a number")
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite")
    return float(v)


class Domain:
    """Subclasses set the class attributes and implement `_run(p, seed)` (+ optional `_check(p)`)."""

    name: str
    label: str
    category: str
    parameters: list[DomainParam]
    assumptions: str
    analytic_checks: list[str]
    detail: str = ""
    availability: Availability = Availability.simulation

    def describe(self) -> SimDomainOut:
        return SimDomainOut(name=self.name, label=self.label, category=self.category,
                            availability=self.availability, parameters=self.parameters,
                            assumptions=self.assumptions, analytic_checks=self.analytic_checks, detail=self.detail)

    def validate_params(self, params: dict[str, Any]) -> dict[str, Any]:
        declared = {p.name: p for p in self.parameters}
        unknown = sorted(set(params) - set(declared))
        if unknown:
            raise ValueError(f"unknown parameter(s): {', '.join(unknown)}")
        out: dict[str, Any] = {}
        for p in self.parameters:
            v = params.get(p.name, p.default)
            if p.type == "str":
                if not isinstance(v, str):
                    raise ValueError(f"{p.name} must be a string")
                ch = _choices(p)
                if ch and v not in ch:
                    raise ValueError(f"{p.name} must be one of {ch}")
            elif p.type == "bool":
                if not isinstance(v, bool):
                    raise ValueError(f"{p.name} must be a boolean")
            elif p.type == "int":
                f = _num(p.name, v)
                if f != int(f):
                    raise ValueError(f"{p.name} must be an integer")
                v = int(f)
            elif p.type == "float":
                v = _num(p.name, v)
            else:
                raise ValueError(f"unsupported parameter type {p.type}")
            if p.type in ("int", "float"):
                if p.min is not None and v < p.min:
                    raise ValueError(f"{p.name} must be >= {p.min}")
                if p.max is not None and v > p.max:
                    raise ValueError(f"{p.name} must be <= {p.max}")
            out[p.name] = v
        self._check(out)
        return out

    def _check(self, p: dict[str, Any]) -> None:  # cross-parameter validation
        return None

    def run(self, params: dict[str, Any], seed: int) -> SimDomainResult:
        res = self._run(self.validate_params(params), seed)
        res.summary.setdefault("domain", self.name)
        res.summary.setdefault("mode", "simulation")
        return res

    def _run(self, p: dict[str, Any], seed: int) -> SimDomainResult:
        raise NotImplementedError
