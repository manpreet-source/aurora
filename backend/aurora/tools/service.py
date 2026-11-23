"""Tool registry, per-agent allowlists (default deny) and the guarded execution gateway.

Order of checks in `ToolGateway.execute` (each refusal is logged): unknown tool -> disabled -> agent allowlist ->
argument validation -> STOP -> security policy `tool.invoke.<name>` (+ exact-args approval) -> run with timeout ->
redact + injection-scan the output (always marked untrusted). The model is never the authority on any of this.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..clock import utcnow
from ..config import Settings
from ..contracts.common import AuthContext, Availability, Page, RiskLevel
from ..contracts.protocols import PLUGIN_TOOL
from ..contracts.security import Decision, ScanVerdict
from ..contracts.tools import (
    BUILTIN_TOOLS,
    AllowlistOut,
    ToolExecutionOut,
    ToolOut,
    ToolResult,
    ToolStatus,
    ToolUpdate,
)
from ..errors import AppError, ApprovalRequired, Conflict, NotFound, SystemStopped, ValidationFailed
from ..pagination import paginate
from ..security import scanners
from ..security import service as security
from ..security.policy import PolicySpec, evaluate_policies
from ..security.risk import TOOL_NAME_RE, TOOL_PREFIX, tool_allowlist
from .executors import BuiltinTool, ToolBlocked, ToolFailed, build_builtins
from .models import ToolAllowlistEntry, ToolExecution, ToolSetting

AGENT_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_.\-]{0,79}$")
MAX_TIMEOUT = 120.0
MAX_OUTPUT_CHARS = 200_000
_OUTCOME = {ToolStatus.succeeded: "success", ToolStatus.failed: "failure", ToolStatus.timeout: "failure"}
_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="aurora-tool")
PER_TOOL_SLOTS = 4  # a hung tool can occupy at most this many pool threads; further calls fail fast
_slots: dict[str, threading.BoundedSemaphore] = {}
_slots_lock = threading.Lock()


def _slot(name: str) -> threading.BoundedSemaphore:
    with _slots_lock:
        return _slots.setdefault(name, threading.BoundedSemaphore(PER_TOOL_SLOTS))


def args_hash(tool: str, args: dict[str, Any]) -> str:
    raw = json.dumps({"tool": tool, "args": args}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _preview_args(args: dict[str, Any]) -> dict[str, Any]:
    def trunc(v: Any, d: int = 0) -> Any:
        if isinstance(v, str):
            return v if len(v) <= 200 else v[:200] + "...[truncated]"
        if isinstance(v, dict) and d < 4:
            return {str(k): trunc(x, d + 1) for k, x in list(v.items())[:20]}
        if isinstance(v, list) and d < 4:
            return [trunc(x, d + 1) for x in v[:20]]
        return v if isinstance(v, int | float | bool | type(None)) else str(v)[:200]
    out = scanners.redact_value(args)
    return trunc(out) if isinstance(out, dict) else {}


class _Meta:
    """Uniform view over builtin tools and plugin ToolExecutors."""

    def __init__(self, impl: Any, builtin: bool) -> None:
        self.impl, self.builtin = impl, builtin
        self.name: str = impl.name
        self.description: str = impl.description
        self.risk = RiskLevel(str(impl.risk_level))
        self.egress = bool(getattr(impl, "egress", False))
        self.default_timeout = float(getattr(impl, "default_timeout", 10.0))
        self.uses_db = bool(getattr(impl, "uses_db", False)) if builtin else True

    @property
    def schema(self) -> dict[str, Any]:
        return dict(self.impl.input_schema)

    def availability(self) -> Availability:
        if self.builtin:
            return self.impl.availability()[0]
        return Availability.available


class ToolGateway:
    """Implements contracts.protocols.ToolGateway (registered as service `tool_gateway`)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.builtins: dict[str, BuiltinTool] = build_builtins(settings)
        assert set(self.builtins) == set(BUILTIN_TOOLS)  # nosec B101 - internal invariant / type narrowing, not a security control
        self.register_builtins()

    # ---------------------------------------------------------------- registry
    def register_builtins(self) -> None:
        for t in self.builtins.values():
            tool_allowlist.register(t.name, t.risk_level, t.description)

    def _plugins(self) -> dict[str, _Meta]:
        out: dict[str, _Meta] = {}
        for name, impl in registry.list_plugins(PLUGIN_TOOL).items():
            try:
                if name in self.builtins or not TOOL_NAME_RE.match(name) or impl.name != name:
                    continue  # builtins can never be shadowed by a plugin
                out[name] = _Meta(impl, False)
            except Exception:  # noqa: BLE001, S112 - malformed plugin is ignored, not trusted  # nosec B112 - malformed plugin intentionally skipped
                continue
        return out

    def metas(self) -> dict[str, _Meta]:
        m = {n: _Meta(t, True) for n, t in self.builtins.items()}
        m.update(self._plugins())
        return m

    def resolve(self, name: str) -> _Meta | None:
        m = self.metas().get(name)
        if m is not None and not m.builtin:
            tool_allowlist.register(m.name, m.risk, m.description)  # code-registered plugin => known to the policy engine
        return m

    def _setting(self, db: Session, name: str) -> ToolSetting | None:
        return db.execute(select(ToolSetting).where(ToolSetting.name == name)).scalar_one_or_none()

    def _requires_approval(self, db: Session, ctx: AuthContext, m: _Meta) -> bool:
        specs = [PolicySpec(p.id, p.name, p.action_pattern, RiskLevel(p.risk_level), Decision(p.decision), p.enabled)
                 for p in security.list_policies(db, ctx)]
        tool_allowlist.register(m.name, m.risk, m.description)
        return evaluate_policies(TOOL_PREFIX + m.name, specs, tool_allowlist).decision == Decision.require_approval

    def to_out(self, db: Session, ctx: AuthContext, m: _Meta, s: ToolSetting | None = None) -> ToolOut:
        s = s if s is not None else self._setting(db, m.name)
        return ToolOut(name=m.name, description=m.description, input_schema=m.schema, risk_level=m.risk,
                       requires_approval=self._requires_approval(db, ctx, m),
                       timeout_seconds=(s.timeout_seconds if s and s.timeout_seconds else m.default_timeout),
                       availability=m.availability(), enabled=s.enabled if s else True, builtin=m.builtin,
                       egress=m.egress)

    def list_tools(self, db: Session, ctx: AuthContext) -> list[ToolOut]:
        return [self.to_out(db, ctx, m) for _, m in sorted(self.metas().items())]

    def update_tool(self, db: Session, ctx: AuthContext, name: str, body: ToolUpdate) -> ToolOut:
        m = self.resolve(name)
        if m is None:
            raise NotFound("Tool not found")
        security.require_allowed(db, ctx, "tools.update", resource=name)
        s = self._setting(db, name)
        if s is None:
            s = ToolSetting(tenant_id=ctx.tenant_id, name=name, enabled=True)
            db.add(s)
        changes = body.model_dump(exclude_unset=True)
        if "enabled" in changes and body.enabled is not None:
            s.enabled = body.enabled
        if "timeout_seconds" in changes:
            s.timeout_seconds = body.timeout_seconds
        db.flush()
        audit.record(db, ctx, "tools.update", resource_type="tool", resource_id=name, details=changes)
        return self.to_out(db, ctx, m, s)

    # ---------------------------------------------------------------- allowlists
    @staticmethod
    def _al_out(e: ToolAllowlistEntry) -> AllowlistOut:
        return AllowlistOut(agent_key=e.agent_key, tools=list(e.tools or []), updated_at=e.updated_at)

    def list_allowlists(self, db: Session) -> list[AllowlistOut]:
        rows = db.execute(select(ToolAllowlistEntry).order_by(ToolAllowlistEntry.agent_key)).scalars()
        return [self._al_out(e) for e in rows]

    def get_allowlist(self, db: Session, agent_key: str) -> AllowlistOut:
        _check_agent_key(agent_key)
        e = db.execute(select(ToolAllowlistEntry).where(ToolAllowlistEntry.agent_key == agent_key)).scalar_one_or_none()
        return self._al_out(e) if e else AllowlistOut(agent_key=agent_key, tools=[])  # default deny: empty

    def set_allowlist(self, db: Session, ctx: AuthContext, agent_key: str, tools: list[str]) -> AllowlistOut:
        _check_agent_key(agent_key)
        known = set(self.metas())
        unknown = sorted(set(tools) - known)
        if unknown:
            raise ValidationFailed("Unknown tools cannot be allowlisted", details={"unknown": unknown})
        security.require_allowed(db, ctx, "tools.allowlist.update", resource=agent_key)
        clean = sorted(set(tools))
        e = db.execute(select(ToolAllowlistEntry).where(ToolAllowlistEntry.agent_key == agent_key)).scalar_one_or_none()
        before = list(e.tools) if e else []
        if e is None:
            e = ToolAllowlistEntry(tenant_id=ctx.tenant_id, agent_key=agent_key, tools=clean)
            db.add(e)
        else:
            e.tools, e.updated_at = clean, utcnow()
        db.flush()
        audit.record(db, ctx, "tools.allowlist.update", resource_type="tool_allowlist", resource_id=agent_key,
                     details={"before": before, "after": clean})
        return self._al_out(e)

    # ---------------------------------------------------------------- executions log
    @staticmethod
    def _ex_out(r: ToolExecution) -> ToolExecutionOut:
        return ToolExecutionOut(
            id=r.id, tool=r.tool, agent_key=r.agent_key, run_id=r.run_id, status=ToolStatus(r.status),
            args_hash=r.args_hash, args_preview=r.args_preview or {}, output_preview=r.output_preview, error=r.error,
            risk_level=RiskLevel(r.risk_level), duration_ms=r.duration_ms, created_by=r.created_by,
            created_at=r.created_at)

    def list_executions(self, db: Session, *, limit: int | None, cursor: str | None, tool: str | None,
                        status: ToolStatus | None, agent_key: str | None,
                        run_id: uuid.UUID | None, ctx: AuthContext) -> Page[ToolExecutionOut]:
        stmt = select(ToolExecution)
        if not ctx.can("tools:manage"):  # previews can echo the caller's private memory/document hits
            stmt = stmt.where(ToolExecution.created_by == ctx.user_id)
        if tool:
            stmt = stmt.where(ToolExecution.tool == tool)
        if status:
            stmt = stmt.where(ToolExecution.status == status.value)
        if agent_key:
            stmt = stmt.where(ToolExecution.agent_key == agent_key)
        if run_id:
            stmt = stmt.where(ToolExecution.run_id == run_id)
        rows, nxt = paginate(db, stmt, ToolExecution, limit=limit, cursor=cursor)
        return Page[ToolExecutionOut](items=[self._ex_out(r) for r in rows], next_cursor=nxt)

    def get_execution(self, db: Session, execution_id: uuid.UUID, ctx: AuthContext) -> ToolExecutionOut:
        r = db.execute(select(ToolExecution).where(ToolExecution.id == execution_id)).scalar_one_or_none()
        if r is None or (r.created_by != ctx.user_id and not ctx.can("tools:manage")):
            raise NotFound("Execution not found")
        return self._ex_out(r)

    # ---------------------------------------------------------------- execute
    def _finish(self, db: Session, ctx: AuthContext, tool: str, risk: RiskLevel, ahash: str, args: dict[str, Any],
                agent_key: str | None, run_id: uuid.UUID | None, t0: float, status: ToolStatus, *,
                output: Any = None, error: str | None = None, scan: str | None = None,
                approval_id: uuid.UUID | None = None) -> ToolResult:
        ms = round((time.perf_counter() - t0) * 1000, 3)
        preview = None
        if output is not None:
            preview = scanners.redact_secrets(json.dumps(output, default=str))[:500]
        db.add(ToolExecution(tenant_id=ctx.tenant_id, tool=tool[:64], agent_key=agent_key, run_id=run_id,
                             status=status.value, args_hash=ahash, args_preview=_preview_args(args),
                             output_preview=preview, error=(error or None) and error[:500], risk_level=risk.value,
                             duration_ms=ms, created_by=ctx.user_id))
        outcome = _OUTCOME.get(status, "denied")
        audit.record(db, ctx, "tools.execute", resource_type="tool", resource_id=tool[:64], outcome=outcome,
                     details={"status": status.value, "args_hash": ahash, "agent_key": agent_key,
                              "run_id": str(run_id) if run_id else None, "error": (error or "")[:200]})
        db.flush()
        return ToolResult(status=status, output=output, error=error, duration_ms=ms, untrusted=True,
                          scan_verdict=scan, approval_id=approval_id)

    def execute(self, db: Session, ctx: AuthContext, tool: str, args: dict[str, Any], *,
                agent_key: str | None = None, run_id: uuid.UUID | None = None,
                approval_id: uuid.UUID | None = None) -> ToolResult:
        t0 = time.perf_counter()
        args = args if isinstance(args, dict) else {}
        ahash = args_hash(tool, args)
        m = self.resolve(tool)

        def end(status: ToolStatus, risk: RiskLevel = RiskLevel.high, **kw: Any) -> ToolResult:
            return self._finish(db, ctx, tool, risk, ahash, args, agent_key, run_id, t0, status, **kw)

        if m is None:
            return end(ToolStatus.denied, error="unknown tool (denied by default)")
        risk = m.risk
        s = self._setting(db, tool)
        if s is not None and not s.enabled:
            return end(ToolStatus.denied, risk, error="tool is disabled")
        if agent_key is not None:
            allowed = self.get_allowlist(db, agent_key).tools
            if tool not in allowed:
                return end(ToolStatus.denied, risk, error=f"tool not on allowlist of agent '{agent_key}'")
        if m.builtin:
            try:
                m.impl.args_model(**args)
            except ValidationError as exc:
                msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
                return end(ToolStatus.failed, risk, error=f"invalid arguments: {msg}"[:500])
        try:
            security.assert_not_stopped(db, ctx)
        except SystemStopped:
            return end(ToolStatus.blocked, risk, error="STOP is engaged")
        action = TOOL_PREFIX + tool
        bound = {"tool": tool, "args_hash": ahash}
        specs = [PolicySpec(p.id, p.name, p.action_pattern, RiskLevel(p.risk_level), Decision(p.decision), p.enabled)
                 for p in security.list_policies(db, ctx)]
        verdict = evaluate_policies(action, specs, tool_allowlist)
        if verdict.decision == Decision.deny:
            return end(ToolStatus.denied, risk, error="denied by policy: " + "; ".join(verdict.reasons)[:300])
        err: str | None
        if verdict.decision == Decision.require_approval:
            res = self._approve(db, ctx, action, tool, bound, approval_id)
            if res is not None:
                status, err, aid = res
                return end(status, risk, error=err, approval_id=aid)
        status, output, err = self._run(db, ctx, m, args, s)
        scan = None
        if status == ToolStatus.succeeded and output is not None:
            output = scanners.redact_value(output)
            if tool != "calculator":
                text = json.dumps(output, default=str)
                if len(text) > MAX_OUTPUT_CHARS:
                    return end(ToolStatus.failed, risk, error="output too large")
                sv = security.scan_text(db, ctx, text, source=f"tool:{tool}", resource_ref=tool)
                scan = sv.verdict.value
                if sv.verdict == ScanVerdict.blocked:
                    return end(ToolStatus.blocked, risk, scan=scan,
                               error="output withheld: blocked by the injection scanner")
        return end(status, risk, output=output, error=err, scan=scan)

    def _approve(self, db: Session, ctx: AuthContext, action: str, tool: str, bound: dict[str, Any],
                 approval_id: uuid.UUID | None) -> tuple[ToolStatus, str, uuid.UUID | None] | None:
        """None = approved and consumed. Otherwise (status, error, approval_id)."""
        try:
            if approval_id is not None:
                security.consume_approval(db, ctx, approval_id, action, resource=tool, context=bound)
                return None
            d = security.evaluate(db, ctx, action, resource=tool, context=bound)
            if d.decision == Decision.allow and d.approval_id is not None:
                security.consume_approval(db, ctx, d.approval_id, action, resource=tool, context=bound)
                return None
            if d.decision == Decision.require_approval:
                return ToolStatus.approval_required, "human approval required", d.approval_id
            return ToolStatus.denied, "denied by policy", None
        except Conflict as exc:  # approval exists but is pending / spent / expired
            if approval_id is not None and "pending" in exc.message:
                return ToolStatus.approval_required, "approval is still pending", approval_id
            return ToolStatus.denied, f"approval not usable: {exc.message}", approval_id
        except AppError as exc:  # NotFound / Forbidden (wrong action, params or requester)
            return ToolStatus.denied, f"approval rejected: {exc.message}", approval_id

    def _run(self, db: Session, ctx: AuthContext, m: _Meta, args: dict[str, Any],
             s: ToolSetting | None) -> tuple[ToolStatus, Any, str | None]:
        timeout = min(MAX_TIMEOUT, s.timeout_seconds if s and s.timeout_seconds else m.default_timeout)
        t0 = time.perf_counter()
        try:
            if m.uses_db:  # shares the request Session: run inline, judge the deadline afterwards
                out = m.impl.execute(db, ctx, args)
                if time.perf_counter() - t0 > timeout:
                    return ToolStatus.timeout, None, f"exceeded {timeout:g}s timeout; output discarded"
                return ToolStatus.succeeded, out, None
            slot = _slot(m.name)
            if not slot.acquire(blocking=False):
                return ToolStatus.failed, None, "tool is saturated (earlier calls are still running); retry later"
            try:
                fut = _pool.submit(m.impl.execute, db, ctx, args)  # pure/network tools never touch the Session
            except BaseException:
                slot.release()
                raise
            fut.add_done_callback(lambda _f: slot.release())  # slot stays held while a timed-out thread still runs
            try:
                return ToolStatus.succeeded, fut.result(timeout=timeout), None
            except FutureTimeout:
                fut.cancel()
                return ToolStatus.timeout, None, f"exceeded {timeout:g}s timeout"
        except ToolBlocked as exc:
            return ToolStatus.blocked, None, str(exc)[:500]
        except ToolFailed as exc:
            return ToolStatus.failed, None, str(exc)[:500]
        except ValidationError:
            return ToolStatus.failed, None, "invalid arguments"
        except AppError as exc:
            return ToolStatus.failed, None, exc.message[:500]
        except Exception as exc:  # noqa: BLE001 - tool bugs must not break the caller
            return ToolStatus.failed, None, f"tool error: {type(exc).__name__}"

    def execute_or_raise(self, db: Session, ctx: AuthContext, tool: str, args: dict[str, Any], **kw: Any) -> ToolResult:
        """Route helper: like execute, but an approval requirement becomes HTTP 409 (state is committed first so the
        pending approval and log row survive the request rollback)."""
        r = self.execute(db, ctx, tool, args, **kw)
        if r.status == ToolStatus.approval_required:
            db.commit()
            raise ApprovalRequired("Tool execution requires human approval",
                                   details={"approval_id": str(r.approval_id), "tool": tool})
        return r


def _check_agent_key(agent_key: str) -> None:
    if not AGENT_KEY_RE.match(agent_key):
        raise ValidationFailed("Invalid agent key", details={"field": "agent_key"})
