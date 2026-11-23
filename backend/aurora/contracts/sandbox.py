"""sandbox contract: isolated execution of untrusted/generated code. Honest about what is NOT guaranteed."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from .common import Availability, RequestSchema, Schema

Purpose = Literal["manual", "eval", "innovation", "evolution", "training"]  # policy action = sandbox.run.<purpose>


class SandboxBackendName(StrEnum):
    subprocess = "subprocess"  # temp workspace, scrubbed env, rlimits, timeout; NOT a security boundary
    container = "container"  # docker CLI; Availability.unavailable when docker is missing


class IsolationLevel(StrEnum):
    best_effort = "best_effort"  # run with whatever the backend can give; report what was achieved
    strict = "strict"  # REFUSE to run if network/fs isolation cannot be guaranteed by the backend


class SandboxRunStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"  # code ran, non-zero exit or tests failed
    timeout = "timeout"
    refused = "refused"  # strict isolation requested but not achievable / policy denied / static analysis blocked
    error = "error"  # sandbox infrastructure error


class GuaranteeReport(Schema):
    """Truthful per-run statement. `False` means NOT guaranteed (not merely 'not tested')."""

    scrubbed_env: bool
    temp_workspace: bool
    cpu_time_limit: bool
    memory_limit: bool  # RLIMIT_AS is not enforced on macOS: reported False there
    wall_timeout: bool
    network_disabled: bool  # subprocess backend cannot disable network on this OS => False
    filesystem_isolated: bool  # subprocess backend: False (can read the host FS as the same user)
    process_isolated: bool
    notes: list[str] = Field(default_factory=list)


class StaticFinding(Schema):
    tool: str  # ruff | bandit | builtin
    rule: str
    severity: str  # info | low | medium | high
    line: int | None = None
    message: str


class StaticAnalysisOut(Schema):
    tools_run: list[str]
    tools_unavailable: list[str]
    findings: list[StaticFinding]
    blocked: bool  # high-severity finding => run refused unless explicitly overridden by policy (never by the model)


class RunTestSummary(Schema):
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    details: list[dict[str, Any]] = Field(default_factory=list)


class SandboxRequest(Schema):
    """Cross-module request type (see protocols.Sandbox). Internal callers use this directly."""

    language: str = "python"
    code: str = Field(max_length=200_000)
    tests: str | None = Field(default=None, max_length=200_000)  # pytest-style test module run against `code`
    files: dict[str, str] = Field(default_factory=dict)  # extra workspace files (relative paths only)
    backend: SandboxBackendName = SandboxBackendName.subprocess
    isolation: IsolationLevel = IsolationLevel.best_effort
    timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    cpu_seconds: int = Field(default=10, ge=1, le=120)
    memory_mb: int = Field(default=256, ge=16, le=4096)
    static_analysis: bool = True
    purpose: Purpose = "manual"


class SandboxRunIn(RequestSchema):
    language: str = "python"
    code: str = Field(max_length=200_000)
    tests: str | None = Field(default=None, max_length=200_000)
    files: dict[str, str] = Field(default_factory=dict)
    backend: SandboxBackendName = SandboxBackendName.subprocess
    isolation: IsolationLevel = IsolationLevel.best_effort
    timeout_seconds: float = Field(default=10.0, gt=0, le=120)
    memory_mb: int = Field(default=256, ge=16, le=4096)
    static_analysis: bool = True
    purpose: Purpose = "manual"
    approval_id: uuid.UUID | None = None  # bound approval when policy requires it (action `sandbox.run.<purpose>`)


class SandboxResult(Schema):
    status: SandboxRunStatus
    backend: SandboxBackendName
    isolation_requested: IsolationLevel
    guarantees: GuaranteeReport
    exit_code: int | None = None
    stdout: str = ""  # truncated to 64 KB each; full logs are stored as artifacts
    stderr: str = ""
    duration_ms: float = 0.0
    timed_out: bool = False
    tests: RunTestSummary | None = None
    static_analysis: StaticAnalysisOut | None = None
    artifacts: list[str] = Field(default_factory=list)
    refused_reason: str | None = None


class SandboxRunOut(SandboxResult):
    id: uuid.UUID
    purpose: Purpose
    code_sha256: str
    created_by: uuid.UUID
    created_at: datetime
    finished_at: datetime | None = None


class SandboxArtifactOut(Schema):
    name: str
    size: int
    sha256: str
    content_type: str


class SandboxBackendOut(Schema):
    name: SandboxBackendName
    availability: Availability
    guarantees: GuaranteeReport
    detail: str = ""


class SandboxCapabilitiesOut(Schema):
    backends: list[SandboxBackendOut]
    languages: list[str]
    static_tools: dict[str, bool]  # ruff / bandit availability
    statement: str  # plain-language non-guarantees (subprocess sandbox is not a security boundary)


class AnalyzeIn(RequestSchema):
    code: str = Field(max_length=200_000)
