"""robotics contract: adapter interface + registry, device/profile records, SIMULATED robot (sim_core-driven).
Every actuation command is HIGH risk and needs a bound approval. Real adapters report unavailable."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, RiskLevel, Schema


class AdapterKind(StrEnum):
    simulated = "simulated"
    real = "real"


class AdapterOut(Schema):
    name: str  # simulated_arm | ros2 | serial | ...
    kind: AdapterKind
    availability: Availability  # real adapters: unavailable (no hardware/SDK); simulated: simulation
    description: str
    supported_actions: list[str]
    detail: str = ""


class ProfileCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    adapter: str
    limits: dict[str, Any] = Field(default_factory=dict)  # joint ranges, max speed, workspace bounds (enforced pre-approval)
    description: str = Field(default="", max_length=2000)


class ProfileOut(Schema):
    id: uuid.UUID
    name: str
    adapter: str
    limits: dict[str, Any]
    description: str
    created_at: datetime


class DeviceCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=120)
    adapter: str
    profile_id: uuid.UUID | None = None
    connection: dict[str, Any] = Field(default_factory=dict)  # never holds secrets; simulated adapters need none


class DeviceOut(Schema):
    id: uuid.UUID
    name: str
    adapter: str
    profile_id: uuid.UUID | None
    kind: AdapterKind
    availability: Availability
    simulated: bool
    state: dict[str, Any]
    created_at: datetime


class CommandStatus(StrEnum):
    pending_approval = "pending_approval"
    rejected = "rejected"  # denied by limits/policy/approval
    executed = "executed"  # for simulated adapters: executed IN SIMULATION
    failed = "failed"
    unavailable = "unavailable"


class CommandIn(RequestSchema):
    action: str = Field(min_length=1, max_length=60)  # e.g. move_joint, move_to, gripper, stop
    params: dict[str, Any] = Field(default_factory=dict)
    approval_id: uuid.UUID | None = None  # must be bound to exactly (device, action, params hash)


class CommandOut(Schema):
    id: uuid.UUID
    device_id: uuid.UUID
    action: str
    params: dict[str, Any]
    risk_level: RiskLevel = RiskLevel.high  # constant: every actuation is HIGH
    status: CommandStatus
    approval_id: uuid.UUID | None
    simulated: bool
    result: dict[str, Any] | None
    error: str | None
    issued_by: uuid.UUID
    created_at: datetime
