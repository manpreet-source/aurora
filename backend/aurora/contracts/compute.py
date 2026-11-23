"""compute contract: hardware detection, local/cloud placement decision, limits."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from .common import RequestSchema, Schema


class GpuInfo(Schema):
    vendor: str  # nvidia | apple | amd | none
    name: str
    memory_mb: int | None = None
    backend: str  # cuda | metal | rocm | none


class HardwareOut(Schema):
    cpu_model: str
    cpu_logical: int
    cpu_physical: int | None
    ram_total_mb: int
    disk_total_gb: int
    disk_free_gb: int
    os: str
    arch: str
    python: str
    gpus: list[GpuInfo]
    accelerator: str  # cuda | metal | none
    detected_at: datetime


class ComputeStatusOut(Schema):
    cpu_percent: float
    ram_percent: float
    ram_available_mb: int
    load_avg_1m: float | None
    active_leases: int
    queued: int
    cloud_enabled: bool
    sampled_at: datetime


class ComputeLimits(Schema):
    max_concurrent_tasks: int = 2
    max_cpu_percent: float = 85.0
    max_ram_percent: float = 85.0
    cloud_enabled: bool = False
    cloud_requires_approval: bool = True


class ComputeLimitsUpdate(RequestSchema):
    max_concurrent_tasks: int | None = Field(default=None, ge=1, le=64)
    max_cpu_percent: float | None = Field(default=None, ge=10, le=100)
    max_ram_percent: float | None = Field(default=None, ge=10, le=100)
    cloud_enabled: bool | None = None
    cloud_requires_approval: bool | None = None


class Sensitivity(StrEnum):
    public = "public"
    internal = "internal"
    confidential = "confidential"  # never leaves the machine


class WorkloadIn(RequestSchema):
    kind: str
    est_memory_mb: int = 256
    est_tokens: int = 0
    needs_gpu: bool = False
    latency_sensitive: bool = False
    data_sensitivity: Sensitivity = Sensitivity.internal


class PlacementTarget(StrEnum):
    local = "local"
    cloud = "cloud"
    queue = "queue"  # local, but wait for capacity
    deny = "deny"


class PlacementDecision(Schema):
    target: PlacementTarget
    reason: str
    requires_approval: bool = False
    constraints: dict[str, float | int | str | bool] = Field(default_factory=dict)
    cloud_available: bool = False  # honest: no cloud executor is implemented in Phase 1
