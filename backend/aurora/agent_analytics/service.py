"""Metrics from REAL stored records, read-only.

Sources (reflected read-only, tenant-filtered; any missing table is reported in `notes`, never invented):
  * messages    (agent_messages): an *execution* of agent X = a `result` (success) or `error` (failure) message whose
                sender is X. Latency = payload.latency_ms, else created_at minus the parent message's created_at.
                Optional payload keys: cost_usd, total_tokens, tool_calls, simulated.
  * invocations (agent_roster): one row per real roster invocation. succeeded = success; failed / limit_exceeded =
                failure; `denied` (refused by policy/scope, nothing executed) is not an execution. Latency =
                duration_ms; tool_calls and simulated come from the row. An invocation whose run already has a
                result/error message from the same agent is not counted twice.
  * runs        (agent_messages): `simulated` flag; entry_agent for run-level feedback.
  * edges       (agent_messages): delegations initiated by the agent; accepted = status delegated|completed.
  * conflicts   (agent_messages): conflicts naming the agent in `agents`.
  * feedback    (collab): rows with correctness set, target_type message|agent_run -> agent; accuracy = share correct.
Collaboration quality = clamp((accepted - conflicts) / delegations, 0, 1); None without delegations.
Simulated executions count in runs/reliability but never in accuracy.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.orm import Session

from aurora.clock import ensure_utc, utcnow
from aurora.contracts.agent_analytics import (
    AgentStatsList,
    AgentStatsOut,
    CompareIn,
    CompareOut,
    CompareRow,
)

TABLE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "messages": ("agent_messages_messages", "agent_messages_message", "agent_messages"),
    "runs": ("agent_messages_runs", "agent_messages_run", "agent_runs"),
    "invocations": ("agent_roster_invocation",),
    "edges": ("agent_messages_edge", "agent_messages_edges", "agent_messages_delegation_edges", "agent_messages_delegations"),
    "conflicts": ("agent_messages_conflicts", "agent_messages_conflict"),
    "feedback": ("collab_feedback",),
}
DEFAULT_WINDOW = timedelta(days=30)
ACCEPTED_EDGE = {"delegated", "completed"}
# metric -> True when higher is better
METRICS: dict[str, bool] = {"reliability": True, "accuracy": True, "collaboration_quality": True,
                            "avg_latency_ms": False, "p95_latency_ms": False, "cost_usd": False}


def _reflect(db: Session, logical: str) -> list[Table]:
    """Every existing candidate name of the logical table (they are alternative spellings of the same data)."""
    bind = db.get_bind()
    insp = inspect(bind)
    return [Table(name, MetaData(), autoload_with=bind) for name in TABLE_CANDIDATES[logical] if insp.has_table(name)]


def _rows(db: Session, tables: list[Table], tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for table in tables:
        stmt = select(table)
        if "tenant_id" in table.c:
            stmt = stmt.where(table.c.tenant_id == tenant_id)
        out.extend(dict(r._mapping) for r in db.execute(stmt))
    return out


def _dt(v: Any) -> datetime | None:
    return ensure_utc(v) if isinstance(v, datetime) else None


def _json(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _sid(v: Any) -> str:
    return str(v).replace("-", "").lower() if v is not None else ""


def _p95(values: Sequence[float]) -> float:
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]


@dataclass
class _Acc:
    successes: int = 0
    failures: int = 0
    simulated: int = 0
    latencies: list[float] = field(default_factory=list)
    cost: float = 0.0
    has_cost: bool = False
    tokens: int = 0
    has_tokens: bool = False
    tool_calls: int = 0
    graded: int = 0
    correct: int = 0
    delegations: int = 0
    accepted: int = 0
    conflicts: int = 0


def compute(db: Session, tenant_id: uuid.UUID, since: datetime, until: datetime
            ) -> tuple[dict[str, AgentStatsOut], list[str]]:
    notes: list[str] = []
    tables = {k: _reflect(db, k) for k in TABLE_CANDIDATES}
    for k, t in tables.items():
        if not t:
            notes.append(f"source '{k}' not available (table not present); related metrics are empty")
    msgs_all = _rows(db, tables["messages"], tenant_id)
    by_id = {_sid(m["id"]): m for m in msgs_all}
    runs = {_sid(r["id"]): r for r in _rows(db, tables["runs"], tenant_id)}
    acc: dict[str, _Acc] = {}

    def a(key: str) -> _Acc:
        return acc.setdefault(key, _Acc())

    def in_range(v: Any) -> bool:
        d = _dt(v)
        return d is not None and since <= d <= until

    sim_msgs: set[str] = set()
    for m in msgs_all:
        mtype = str(m.get("type"))
        if mtype not in ("result", "error") or not in_range(m.get("created_at")):
            continue
        key = str(m.get("sender"))
        x = a(key)
        pl = _json(m.get("payload"))
        if mtype == "result":
            x.successes += 1
        else:
            x.failures += 1
        run = runs.get(_sid(m.get("run_id")))
        if pl.get("simulated") is True or (run is not None and run.get("simulated")):
            x.simulated += 1
            sim_msgs.add(_sid(m["id"]))
        lat = _num(pl.get("latency_ms"))
        if lat is None:
            parent = by_id.get(_sid(m.get("parent_message_id")))
            c, p = _dt(m.get("created_at")), _dt(parent.get("created_at")) if parent else None
            if c and p and c >= p:
                lat = (c - p).total_seconds() * 1000.0
        if lat is not None:
            x.latencies.append(lat)
        cost = _num(pl.get("cost_usd"))
        if cost is not None:
            x.cost += cost
            x.has_cost = True
        tok = _num(pl.get("total_tokens"))
        if tok is not None:
            x.tokens += int(tok)
            x.has_tokens = True
        tc = _num(pl.get("tool_calls"))
        if tc is not None:
            x.tool_calls += int(tc)

    counted = {(_sid(m.get("run_id")), str(m.get("sender"))) for m in msgs_all
               if str(m.get("type")) in ("result", "error") and in_range(m.get("created_at"))}
    for iv in _rows(db, tables["invocations"], tenant_id):
        status = str(iv.get("status"))
        if status not in ("succeeded", "failed", "limit_exceeded") or not in_range(iv.get("created_at")):
            continue
        key = str(iv.get("agent_key"))
        if (_sid(iv.get("run_id")), key) in counted:
            continue
        x = a(key)
        if status == "succeeded":
            x.successes += 1
        else:
            x.failures += 1
        run = runs.get(_sid(iv.get("run_id")))
        if iv.get("simulated") or (run is not None and run.get("simulated")):
            x.simulated += 1
        lat = _num(iv.get("duration_ms"))
        if lat is not None:
            x.latencies.append(lat)
        tc = _num(iv.get("tool_calls"))
        if tc is not None:
            x.tool_calls += int(tc)

    for e in _rows(db, tables["edges"], tenant_id):
        run = runs.get(_sid(e.get("run_id")))
        stamp = e.get("created_at") or (run.get("created_at") if run else None)
        if stamp is not None and not in_range(stamp):
            continue
        x = a(str(e.get("from_agent")))
        x.delegations += 1
        if str(e.get("status")) in ACCEPTED_EDGE:
            x.accepted += 1

    for cf in _rows(db, tables["conflicts"], tenant_id):
        if not in_range(cf.get("created_at")):
            continue
        agents = cf.get("agents")
        for key in set(agents if isinstance(agents, list) else []):
            a(str(key)).conflicts += 1

    for f in _rows(db, tables["feedback"], tenant_id):
        if f.get("correctness") is None or not in_range(f.get("created_at")):
            continue
        ttype, tid = str(f.get("target_type")), _sid(f.get("target_id"))
        fkey: str | None = None
        simulated = False
        if ttype == "message" and tid in by_id:
            fkey = str(by_id[tid].get("sender"))
            run = runs.get(_sid(by_id[tid].get("run_id")))
            simulated = tid in sim_msgs or _json(by_id[tid].get("payload")).get("simulated") is True \
                or bool(run and run.get("simulated"))
        elif ttype == "agent_run" and tid in runs:
            fkey = str(runs[tid].get("entry_agent"))
            simulated = bool(runs[tid].get("simulated"))
        if fkey is None or simulated:
            continue
        x = a(fkey)
        x.graded += 1
        x.correct += 1 if f.get("correctness") else 0

    out = {k: _to_out(k, x) for k, x in acc.items()}
    return out, notes


def _to_out(key: str, x: _Acc) -> AgentStatsOut:
    runs = x.successes + x.failures
    quality = None
    if x.delegations:
        quality = max(0.0, min(1.0, (x.accepted - x.conflicts) / x.delegations))
    return AgentStatsOut(
        agent_key=key, runs=runs, successes=x.successes, failures=x.failures,
        reliability=x.successes / runs if runs else None,
        accuracy=x.correct / x.graded if x.graded else None, accuracy_n=x.graded,
        avg_latency_ms=sum(x.latencies) / len(x.latencies) if x.latencies else None,
        p95_latency_ms=_p95(x.latencies) if x.latencies else None,
        cost_usd=x.cost if x.has_cost else None, total_tokens=x.tokens if x.has_tokens else None,
        tool_calls=x.tool_calls, collaboration_quality=quality, delegations=x.delegations,
        conflicts=x.conflicts, simulated_runs=x.simulated)


def _window(since: datetime | None, until: datetime | None) -> tuple[datetime, datetime]:
    u = ensure_utc(until) if until else utcnow()
    s = ensure_utc(since) if since else u - DEFAULT_WINDOW
    return s, u


def _empty(key: str) -> AgentStatsOut:
    return AgentStatsOut(agent_key=key, runs=0, successes=0, failures=0)


def list_stats(db: Session, tenant_id: uuid.UUID, since: datetime | None, until: datetime | None) -> AgentStatsList:
    s, u = _window(since, until)
    stats, notes = compute(db, tenant_id, s, u)
    items = sorted(stats.values(), key=lambda r: r.agent_key)
    if not items:
        notes.append("no agent executions in range")
    return AgentStatsList(since=s, until=u, items=items, notes=notes)


def agent_stats(db: Session, tenant_id: uuid.UUID, key: str, since: datetime | None,
                until: datetime | None) -> AgentStatsOut:
    s, u = _window(since, until)
    stats, _ = compute(db, tenant_id, s, u)
    return stats.get(key) or _empty(key)


def compare(db: Session, tenant_id: uuid.UUID, body: CompareIn) -> CompareOut:
    s, u = _window(body.since, body.until)
    stats, notes = compute(db, tenant_id, s, u)
    keys = list(dict.fromkeys(body.agent_keys))
    rows: list[CompareRow] = []
    for metric, higher in METRICS.items():
        values: dict[str, float | None] = {k: getattr(stats.get(k) or _empty(k), metric) for k in keys}
        have = {k: v for k, v in values.items() if v is not None}
        best: str | None = None
        if len(have) >= 2:
            target = max(have.values()) if higher else min(have.values())
            winners = [k for k, v in have.items() if v == target]
            best = winners[0] if len(winners) == 1 else None  # ties have no single best
        rows.append(CompareRow(metric=metric, values=values, best=best))
    missing = [k for k in keys if k not in stats]
    if missing:
        notes.append(f"no executions in range for: {', '.join(missing)}")
    return CompareOut(rows=rows, notes=notes)

