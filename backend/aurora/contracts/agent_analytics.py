"""agent_analytics contract: per-agent metrics computed from REAL executions. No data -> nulls / empty lists."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .common import RequestSchema, Schema


class AgentStatsOut(Schema):
    agent_key: str
    runs: int  # sample size; metrics below are None when the sample cannot support them
    successes: int
    failures: int
    reliability: float | None = None  # successes / runs
    accuracy: float | None = None  # from graded evaluations/feedback with correctness set; None when none exist
    accuracy_n: int = 0
    avg_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    cost_usd: float | None = None
    total_tokens: int | None = None
    tool_calls: int = 0
    collaboration_quality: float | None = None  # accepted delegations / delegations; conflicts penalised
    delegations: int = 0
    conflicts: int = 0
    simulated_runs: int = 0  # runs that used the deterministic fallback/stub model (excluded from accuracy claims)


class AgentStatsList(Schema):
    since: datetime
    until: datetime
    items: list[AgentStatsOut]
    notes: list[str] = Field(default_factory=list)  # e.g. "no agent executions in range"


class CompareIn(RequestSchema):
    agent_keys: list[str] = Field(min_length=2, max_length=12)
    since: datetime | None = None
    until: datetime | None = None


class CompareRow(Schema):
    metric: str
    values: dict[str, float | None]  # agent key -> value (None = no data)
    best: str | None = None  # None when fewer than two agents have data


class CompareOut(Schema):
    rows: list[CompareRow]
    notes: list[str] = Field(default_factory=list)
