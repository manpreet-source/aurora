"""sim_core contract: scenarios (with REQUIRED assumptions + validation docs), seeded reproducible runs, export, compare."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class SimRunState(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class ScenarioCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=160)
    domain: str = Field(max_length=60)  # registered domain plugin (GET /simulation/domains)
    parameters: dict[str, Any] = Field(default_factory=dict)  # validated against the domain's parameter schema
    assumptions: str = Field(min_length=20, max_length=8000)  # REQUIRED: what the model assumes/ignores
    validation_notes: str = Field(min_length=20, max_length=8000)  # REQUIRED: how results were/can be checked
    description: str = Field(default="", max_length=2000)


class ScenarioUpdate(RequestSchema):
    name: str | None = Field(default=None, max_length=160)
    parameters: dict[str, Any] | None = None
    assumptions: str | None = Field(default=None, min_length=20, max_length=8000)
    validation_notes: str | None = Field(default=None, min_length=20, max_length=8000)
    description: str | None = None


class ScenarioOut(Schema):
    id: uuid.UUID
    name: str
    domain: str
    parameters: dict[str, Any]
    assumptions: str
    validation_notes: str
    description: str
    version: int
    run_count: int = 0
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ValidateScenarioOut(Schema):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    normalised_parameters: dict[str, Any] | None = None


class SimRunCreate(RequestSchema):
    seed: int = 0
    overrides: dict[str, Any] = Field(default_factory=dict)  # parameter overrides (validated)
    async_task: bool = False  # True: run as task kind `simulation.run`


class SimRunOut(Schema):
    id: uuid.UUID
    scenario_id: uuid.UUID
    scenario_version: int
    domain: str
    state: SimRunState
    seed: int
    parameters: dict[str, Any]  # effective parameters after overrides
    summary: dict[str, Any]  # scalar results (computed)
    series_keys: list[str]  # names of stored time series / tables
    mode: str = "simulation"  # always "simulation": results describe a MODEL, not reality
    assumptions: str  # copied from the scenario at run time (immutable record)
    duration_ms: float | None = None
    task_id: uuid.UUID | None = None
    error: str | None = None
    created_by: uuid.UUID
    created_at: datetime


class CompareRunsIn(RequestSchema):
    run_ids: list[uuid.UUID] = Field(min_length=2, max_length=10)
    keys: list[str] | None = None  # summary keys to compare; default = common numeric keys


class CompareRunsOut(Schema):
    run_ids: list[uuid.UUID]
    rows: list[dict[str, Any]]  # [{key, values: {run_id: number|None}, spread}]
    same_scenario: bool
    notes: list[str]


class SimDomainResult(Schema):
    """What a domain plugin returns from `run` (see protocols.SimulationEngine / SimDomain)."""

    summary: dict[str, Any]
    series: dict[str, list[float]] = Field(default_factory=dict)
    tables: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class DomainParam(Schema):
    name: str
    type: str  # float | int | str | bool | list[float]
    default: Any = None
    min: float | None = None
    max: float | None = None
    unit: str | None = None
    description: str = ""


class SimDomainOut(Schema):
    name: str  # physics.projectile, physics.pendulum, math.*, economics.*, logistics.queue, energy.*, environment.population
    label: str
    category: str
    availability: Availability
    parameters: list[DomainParam]
    assumptions: str  # documented assumptions of the domain model
    analytic_checks: list[str]  # which closed-form checks the tests verify
    detail: str = ""


class SimEngineStatusOut(Schema):
    mode: str = "simulation"
    domains: int
    external_engines: dict[str, Availability]  # {"mujoco": unavailable, "isaac": unavailable}
