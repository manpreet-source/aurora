"""Roster runtime: seeding, invocation (scope + RBAC + limits + audit + persistence) and the `AgentRuntime` service."""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy.orm import Session

from .. import registry
from ..audit import service as audit
from ..contracts.agent_registry import AgentConfig, AgentCreate, CollaborationRules
from ..contracts.agent_roster import ROSTER, ROSTER_KEYS, InvokeOut, RosterEntryOut, RosterSpec, SeedOut
from ..contracts.common import AuthContext, Maturity, RiskLevel
from ..contracts.intelligence import CancellationToken
from ..errors import (
    AppError,
    ApprovalRequired,
    BadRequest,
    BudgetExceeded,
    NotFound,
    PolicyDenied,
    Unavailable,
)
from . import ports
from .env import AgentDenied, Env, LimitExceeded
from .handlers import HANDLER_PATHS, HANDLERS
from .models import RosterInvocation
from .prompts import DEFAULT_PROMPTS

log = logging.getLogger("aurora.agent_roster")
_SPECS: dict[str, RosterSpec] = {r.key: r for r in ROSTER}
_JSON = TypeAdapter(Any)
MAX_CONTEXT_BYTES = 200_000
DEFAULT_MAX_TOOL_CALLS = 8  # per invocation when no registry definition supplies a config
_RUN_ERRORS = {"agent_limit_exceeded", "agent_run_not_active"}


def _status_of(defn: Any) -> str:
    s = getattr(defn, "status", None)
    return str(getattr(s, "value", s))


def spec_for(key: str) -> RosterSpec:
    spec = _SPECS.get(key)
    if spec is None:
        raise NotFound(f"unknown roster agent '{key}'", details={"known": list(ROSTER_KEYS)})
    return spec


# ---- listing / seeding ---------------------------------------------------------------------------------------
def list_roster(db: Session, ctx: AuthContext) -> list[RosterEntryOut]:
    have_registry = ports.registry_available()
    out: list[RosterEntryOut] = []
    for spec in ROSTER:
        defn = ports.get_definition(db, ctx, spec.key) if have_registry else None
        seeded = defn is not None
        out.append(RosterEntryOut(
            key=spec.key, name=spec.name, role=spec.role, seeded=seeded,
            enabled=seeded and _status_of(defn) == "enabled", maturity=Maturity.partial,
            handler=HANDLER_PATHS[spec.key], scopes=list(spec.scopes), tools=list(spec.tools)))
    return out


def seed_payload(spec: RosterSpec) -> AgentCreate:
    return AgentCreate(
        key=spec.key, name=spec.name, description=spec.description, role=spec.role, scopes=list(spec.scopes),
        # the registry requires the tools.execute scope for any allowlist entry; roster agents without that scope
        # reach memory/documents through their own scopes instead and get an empty gateway allowlist
        tool_allowlist=list(spec.tools) if "tools.execute" in spec.scopes else [],
        config=AgentConfig(system_prompt=DEFAULT_PROMPTS[spec.key], extra={"roster": True}),
        collaboration=CollaborationRules(may_delegate_to=list(spec.delegates_to)),
        risk_ceiling=RiskLevel.medium)


def seed(db: Session, ctx: AuthContext) -> SeedOut:
    if not ports.registry_available():
        raise Unavailable("agent_registry is not available; the roster cannot be seeded")
    created: list[str] = []
    existing: list[str] = []
    for spec in ROSTER:
        if ports.get_definition(db, ctx, spec.key) is not None:
            existing.append(spec.key)
            continue
        defn = ports.create_definition(db, ctx, seed_payload(spec))
        created.append(spec.key)
        try:
            ports.enable_definition(db, ctx, defn)
        except AppError as exc:  # stays draft/disabled; the roster listing reports enabled=False honestly
            log.warning("roster agent %s created but not enabled: %s", spec.key, exc.code)
    audit.record(db, ctx, "agent_roster.seed", resource_type="agent_roster",
                 details={"created": created, "existing": existing})
    return SeedOut(created=created, existing=existing)


# ---- invocation ------------------------------------------------------------------------------------------------
def _resolve_definition(db: Session, ctx: AuthContext, spec: RosterSpec) -> tuple[Any | None, str | None]:
    """(definition, denial_reason). With no registry module there is nothing that could disable the agent: built-in
    spec applies. With a registry, the agent must be seeded and enabled."""
    if not ports.registry_available():
        return None, None
    defn = ports.get_definition(db, ctx, spec.key)
    if defn is None:
        return None, f"agent '{spec.key}' is not seeded; POST /agent-roster/seed first"
    st = _status_of(defn)
    if st != "enabled":
        return defn, f"agent '{spec.key}' is {st}, not enabled"
    return defn, None


class RosterRuntime:
    """Implements contracts.protocols.AgentRuntime."""

    def invoke(self, db: Session, ctx: AuthContext, agent_key: str, input_text: str, *,
               context: dict[str, Any] | None = None, run_id: uuid.UUID | None = None,
               model_id: uuid.UUID | None = None, cancel: CancellationToken | None = None) -> InvokeOut:
        spec = spec_for(agent_key)
        if not input_text or not input_text.strip():
            raise BadRequest("input must not be empty")
        user_ctx = {k: v for k, v in (context or {}).items() if not str(k).startswith("_")}
        if len(json.dumps(user_ctx, default=str)) > MAX_CONTEXT_BYTES:
            raise BadRequest("context too large")
        from ..security import service as sec

        sec.require_allowed(db, ctx, f"agents.run.{agent_key}")  # STOP / policy: the model is never the authority
        t0 = time.monotonic()
        defn, denial = _resolve_definition(db, ctx, spec)
        owned = False
        rid = run_id
        notes: list[str] = []
        if rid is None and not denial:  # single-agent run tracked by agent_messages when it is available
            rid = ports.create_run(db, ctx, goal=input_text, entry_agent=agent_key)
            owned = rid is not None
            if rid is None:
                notes.append("run tracking unavailable: invocation recorded without an agent_messages run")
        rid = rid or uuid.uuid4()
        status, error, output = "succeeded", None, {}
        env: Env | None = None
        if denial:
            status, error = "denied", denial
        else:
            env = self._env(db, ctx, spec, defn, rid, model_id, cancel, t0)
            env.notes.extend(notes)
            tracked = run_id is not None or owned
            env.tracked = tracked
            if tracked:
                env.on_tool_call = lambda: ports.record_tool_call(db, ctx, rid)
            sp = None
            try:
                if tracked:
                    ports.record_step(db, ctx, rid)  # NotFound for an unknown run propagates (404)
                    db.flush()
                sp = db.begin_nested()  # failure isolation: roll back only the handler's work
                handler_ctx = dict(user_ctx)
                if agent_key == "supervisor":
                    handler_ctx["_runtime"] = self
                output = HANDLERS[agent_key](env, input_text, handler_ctx)
                if db.get_nested_transaction() is sp:  # a handler that committed itself already closed the savepoint
                    sp.commit()
                sp = None
                if output.pop("_status", None) == "failed":
                    status, error = "failed", output.get("error") or output.get("summary")
                    output.pop("error", None)
            except (AgentDenied, PolicyDenied, ApprovalRequired) as exc:
                status, error = "denied", f"{exc.code}: {exc.message}"
            except (LimitExceeded, BudgetExceeded) as exc:
                status, error = "limit_exceeded", f"{exc.code}: {exc.message}"
            except (BadRequest, NotFound):
                raise
            except AppError as exc:
                if exc.code in _RUN_ERRORS:
                    status, error = "limit_exceeded", f"{exc.code}: {exc.message}"
                elif isinstance(exc, Unavailable):
                    status, error = "failed", f"unavailable: {exc.message}"
                else:
                    status, error = "failed", f"{exc.code}: {exc.message}"[:500]
            except Exception as exc:  # noqa: BLE001 - failure isolation: report, never crash the caller
                log.exception("roster agent %s crashed", agent_key)
                if sp is not None and db.get_nested_transaction() is sp:
                    sp.rollback()
                else:  # the handler committed/rolled back the session itself: nothing left to isolate
                    db.rollback()
                status, error = "failed", f"internal error ({type(exc).__name__})"
            finally:
                if sp is not None and db.get_nested_transaction() is sp:
                    sp.commit()  # keep partial (denied/limit) work; only a crash rolls back
        output = _JSON.dump_python(output, mode="json") if output else {}
        output.setdefault("summary", error or "")
        output.setdefault("confidence", None)
        if env is not None and env.notes:
            output["notes"] = env.notes
        res = InvokeOut(agent_key=agent_key, run_id=rid, status=status, output=output,
                        tool_calls=env.tool_calls if env else 0, simulated=bool(env and env.simulated),
                        provider_label=env.provider_label if env else None, error=error)
        self._record(db, ctx, input_text, res, (time.monotonic() - t0) * 1000)
        if owned:
            ports.finish_run(db, ctx, rid, status, error, simulated=res.simulated)
        return res

    def _env(self, db: Session, ctx: AuthContext, spec: RosterSpec, defn: Any | None, rid: uuid.UUID,
             model_id: uuid.UUID | None, cancel: CancellationToken | None, t0: float) -> Env:
        cfg = getattr(defn, "config", None)
        scopes = set(spec.scopes) & set(getattr(defn, "scopes", spec.scopes))  # a definition can narrow, never widen
        allow = set(spec.tools) & set(getattr(defn, "tool_allowlist", spec.tools))
        prompt = (ports.active_prompt(db, ctx.tenant_id, spec.key) or (getattr(cfg, "system_prompt", "") or "").strip()
                  or DEFAULT_PROMPTS[spec.key])
        timeout = float(getattr(cfg, "timeout_seconds", 120) or 120)
        return Env(db=db, ctx=ctx, spec=spec, scopes=frozenset(scopes), allowlist=frozenset(allow), run_id=rid,
                   system_prompt=prompt, temperature=float(getattr(cfg, "temperature", 0.2)),
                   max_tokens=int(getattr(cfg, "max_tokens", 1024)),
                   max_tool_calls=int(getattr(cfg, "max_tool_calls", DEFAULT_MAX_TOOL_CALLS)),
                   model_id=model_id or getattr(cfg, "model_id", None), cancel=cancel, deadline=t0 + timeout)

    @staticmethod
    def _record(db: Session, ctx: AuthContext, input_text: str, res: InvokeOut, duration_ms: float) -> None:
        db.add(RosterInvocation(
            tenant_id=ctx.tenant_id, created_by=ctx.user_id, agent_key=res.agent_key, run_id=res.run_id,
            status=res.status, input_sha256=hashlib.sha256(input_text.encode()).hexdigest(),
            input_chars=len(input_text), output=res.output, tool_calls=res.tool_calls, simulated=res.simulated,
            provider_label=res.provider_label, error=(res.error or None) and res.error[:500], duration_ms=duration_ms))
        audit.record(db, ctx, "agent_roster.invoke", resource_type="agent", resource_id=res.run_id,
                     outcome="success" if res.status == "succeeded" else "denied" if res.status == "denied" else "failure",
                     details={"agent": res.agent_key, "status": res.status, "tool_calls": res.tool_calls,
                              "simulated": res.simulated})
        db.flush()
        registry.emit("agent.run_finished", {"tenant_id": str(ctx.tenant_id), "run_id": str(res.run_id),
                                             "agent": res.agent_key, "status": res.status,
                                             "simulated": res.simulated})


RUNTIME = RosterRuntime()
