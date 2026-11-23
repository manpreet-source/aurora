"""Agent registry service. Scopes are explicit, closed-catalogue and never inherited (template/delegation).
Every edit appends an immutable version. Enabling (or editing an enabled agent) is rejected if the configured
delegation graph would contain a static cycle. All reads/writes are tenant-scoped."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..contracts.agent_registry import (
    AGENT_SCOPES,
    AgentConfig,
    AgentCreate,
    AgentOut,
    AgentStatus,
    AgentTemplateOut,
    AgentUpdate,
    AgentVersionOut,
    CollaborationRules,
    CollaborationRulesOut,
    InstantiateIn,
    ValidateOut,
)
from ..contracts.common import AuthContext, RiskLevel
from ..errors import Conflict, NotFound, ValidationFailed
from ..ids import new_id
from ..pagination import paginate
from .models import AgentDefinition, AgentVersion
from .templates import TEMPLATE_INDEX, TEMPLATES

_RISKY_SCOPES = {"sandbox.run", "tools.execute", "memory.write_unverified", "delegate"}
_TOOL_RE_MAX = 64


# ------------------------------------------------------------------ helpers

def _out(row: AgentDefinition) -> AgentOut:
    return AgentOut(
        id=row.id, identity_id=row.identity_id, key=row.key, name=row.name, description=row.description,
        role=row.role, template_key=row.template_key, status=AgentStatus(row.status), version=row.version,
        scopes=list(row.scopes), tool_allowlist=list(row.tool_allowlist), config=AgentConfig(**row.config),
        collaboration=CollaborationRules(**row.collaboration), risk_ceiling=RiskLevel(row.risk_ceiling),
        builtin=row.builtin, created_by=row.created_by, created_at=row.created_at, updated_at=row.updated_at)


def _snapshot(row: AgentDefinition) -> dict[str, Any]:
    return _out(row).model_dump(mode="json", exclude={"created_at", "updated_at", "created_by"})


def _get_row(db: Session, ctx: AuthContext, id_: uuid.UUID) -> AgentDefinition:
    row = db.execute(select(AgentDefinition).where(AgentDefinition.id == id_,
                                                   AgentDefinition.tenant_id == ctx.tenant_id)).scalar_one_or_none()
    if row is None:
        raise NotFound("Agent not found")
    return row


def _key_row(db: Session, tenant_id: uuid.UUID, key: str) -> AgentDefinition | None:
    return db.execute(select(AgentDefinition).where(AgentDefinition.tenant_id == tenant_id,
                                                    AgentDefinition.key == key)).scalar_one_or_none()


def _tenant_rows(db: Session, tenant_id: uuid.UUID) -> list[AgentDefinition]:
    return list(db.execute(select(AgentDefinition).where(AgentDefinition.tenant_id == tenant_id)).scalars())


def find_cycles(edges: dict[str, list[str]]) -> list[list[str]]:
    """Distinct simple cycles found by DFS (each reported once, rotated to its smallest node)."""
    found: dict[tuple[str, ...], list[str]] = {}
    color: dict[str, int] = {}
    stack: list[str] = []

    def dfs(n: str) -> None:
        color[n] = 1
        stack.append(n)
        for m in sorted(edges.get(n, [])):
            if color.get(m, 0) == 0:
                dfs(m)
            elif color[m] == 1:
                cyc = stack[stack.index(m):]
                i = cyc.index(min(cyc))
                cyc = cyc[i:] + cyc[:i]
                found.setdefault(tuple(cyc), cyc)
        stack.pop()
        color[n] = 2

    for n in sorted(edges):
        if color.get(n, 0) == 0:
            dfs(n)
    return [found[k] for k in sorted(found)]


def _edges(rows: list[AgentDefinition], override: dict[str, list[str]] | None = None) -> dict[str, list[str]]:
    """Delegation edges among ENABLED agents (+ override key -> targets for a candidate)."""
    enabled = {r.key: list(r.collaboration.get("may_delegate_to", [])) for r in rows if r.status == "enabled"}
    if override:
        enabled.update(override)
    return {k: [t for t in v if t in enabled] for k, v in enabled.items()}


def _check_fields(scopes: list[str], tools: list[str], collab: CollaborationRules, key: str | None) -> list[str]:
    errs: list[str] = []
    bad = [s for s in scopes if s not in AGENT_SCOPES]
    if bad:
        errs.append(f"unknown scopes: {bad}")
    if tools and "tools.execute" not in scopes:
        errs.append("tool_allowlist requires the 'tools.execute' scope")
    if len(set(tools)) != len(tools) or any(not t or len(t) > _TOOL_RE_MAX for t in tools):
        errs.append("tool_allowlist entries must be unique, non-empty, <=64 chars")
    if collab.may_delegate_to and "delegate" not in scopes:
        errs.append("may_delegate_to requires the 'delegate' scope")
    if key and (key in collab.may_delegate_to or key in collab.may_receive_from):
        errs.append("an agent cannot delegate to / receive from itself")
    return errs


def _validate(db: Session, tenant_id: uuid.UUID, body: AgentCreate, *, check_key: bool = True) -> ValidateOut:
    errs = _check_fields(body.scopes, body.tool_allowlist, body.collaboration, body.key)
    warns: list[str] = []
    if check_key and _key_row(db, tenant_id, body.key) is not None:
        errs.append(f"agent key '{body.key}' already exists (identities are never reused)")
    tpl: AgentTemplateOut | None = None
    if body.template_key is not None:
        tpl = TEMPLATE_INDEX.get(body.template_key)
        if tpl is None:
            errs.append(f"unknown template '{body.template_key}'")
    if tpl is not None:
        extra = sorted(set(body.scopes) - set(tpl.scopes))
        if extra:
            warns.append(f"scopes broader than template '{tpl.key}': {extra}")
    existing = {r.key for r in _tenant_rows(db, tenant_id) if r.status != "retired"}
    for t in sorted(set(body.collaboration.may_delegate_to) | set(body.collaboration.may_receive_from)):
        if t not in existing and t != body.key:
            warns.append(f"collaboration references unknown agent '{t}'")
    risky = sorted(set(body.scopes) & _RISKY_SCOPES)
    if risky:
        warns.append(f"holds higher-impact scopes {risky}; every action still needs user RBAC and policy approval")
    if body.risk_ceiling in (RiskLevel.high, RiskLevel.critical):
        warns.append(f"risk_ceiling {body.risk_ceiling.value}: actions above medium still require human review")
    return ValidateOut(valid=not errs, errors=errs, warnings=warns)


def _add_version(db: Session, ctx: AuthContext | None, row: AgentDefinition, note: str | None) -> None:
    db.add(AgentVersion(id=new_id(), tenant_id=row.tenant_id, agent_id=row.id, version=row.version,
                        snapshot=_snapshot(row), change_note=note, created_by=ctx.user_id if ctx else None))


# ------------------------------------------------------------------ operations

def validate(db: Session, ctx: AuthContext, body: AgentCreate) -> ValidateOut:
    return _validate(db, ctx.tenant_id, body)


def create_agent(db: Session, ctx: AuthContext, body: AgentCreate, *, builtin: bool = False,
                 audit_action: str = "agents.create") -> AgentOut:
    """Create a draft agent with a fresh identity. `builtin=True` is for the roster seeder only."""
    res = _validate(db, ctx.tenant_id, body)
    if not res.valid:
        raise ValidationFailed("Invalid agent definition", details={"errors": res.errors})
    row = AgentDefinition(
        id=new_id(), identity_id=new_id(), tenant_id=ctx.tenant_id, key=body.key, name=body.name,
        description=body.description, role=body.role, template_key=body.template_key, status="draft", version=1,
        scopes=list(body.scopes), tool_allowlist=list(body.tool_allowlist), config=body.config.model_dump(mode="json"),
        collaboration=body.collaboration.model_dump(mode="json"), risk_ceiling=body.risk_ceiling.value,
        builtin=builtin, created_by=ctx.user_id)
    db.add(row)
    db.flush()
    _add_version(db, ctx, row, "created")
    audit.record(db, ctx, audit_action, resource_type="agent", resource_id=row.id,
                 details={"key": row.key, "identity_id": str(row.identity_id), "scopes": row.scopes,
                          "template_key": row.template_key, "builtin": builtin})
    db.flush()
    return _out(row)


def instantiate(db: Session, ctx: AuthContext, template_key: str, body: InstantiateIn) -> AgentOut:
    tpl = TEMPLATE_INDEX.get(template_key)
    if tpl is None:
        raise NotFound("Template not found")
    try:
        create = AgentCreate(
            key=body.key, name=body.name or tpl.name, description=tpl.description, role=tpl.role,
            template_key=tpl.key, scopes=list(tpl.scopes), tool_allowlist=list(tpl.tool_allowlist),
            config=tpl.config.model_copy(deep=True), collaboration=tpl.collaboration.model_copy(deep=True),
            risk_ceiling=tpl.risk_ceiling)
    except PydanticValidationError as exc:
        raise ValidationFailed("Invalid agent definition", details={"errors": [
            {"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors(include_url=False, include_input=False, include_context=False)]}) from exc
    return create_agent(db, ctx, create, audit_action="agents.instantiate")


def get_agent(db: Session, ctx: AuthContext, id_: uuid.UUID) -> AgentOut:
    return _out(_get_row(db, ctx, id_))


def get_by_key(db: Session, tenant_id: uuid.UUID, key: str) -> AgentOut | None:
    """For sibling modules (roster, messages): the tenant's agent by key, any status."""
    row = _key_row(db, tenant_id, key)
    return _out(row) if row else None


def list_agents(db: Session, ctx: AuthContext, *, limit: int | None, cursor: str | None, status: str | None,
                q: str | None) -> tuple[list[AgentOut], str | None]:
    stmt = select(AgentDefinition).where(AgentDefinition.tenant_id == ctx.tenant_id)
    if status:
        if status not in {s.value for s in AgentStatus}:
            raise ValidationFailed("Invalid status filter", details={"field": "status"})
        stmt = stmt.where(AgentDefinition.status == status)
    if q:
        like = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(func.lower(AgentDefinition.key).like(like, escape="\\"),
                              func.lower(AgentDefinition.name).like(like, escape="\\")))
    rows, nxt = paginate(db, stmt, AgentDefinition, limit=limit, cursor=cursor)
    return [_out(r) for r in rows], nxt


def update_agent(db: Session, ctx: AuthContext, id_: uuid.UUID, body: AgentUpdate) -> AgentOut:
    row = _get_row(db, ctx, id_)
    if row.status == "retired":
        raise Conflict("Retired agents cannot be edited")
    fields = body.model_dump(exclude_unset=True, exclude={"change_note"})
    if not fields:
        raise ValidationFailed("No changes supplied")
    scopes = row.scopes if body.scopes is None else body.scopes
    if body.scopes is not None:
        bad = [s for s in body.scopes if s not in AGENT_SCOPES]
        if bad:
            raise ValidationFailed("Invalid agent definition", details={"errors": [f"unknown scopes: {bad}"]})
        scopes = sorted(set(body.scopes))
    tools = row.tool_allowlist if body.tool_allowlist is None else body.tool_allowlist
    collab = body.collaboration or CollaborationRules(**row.collaboration)
    errs = _check_fields(list(scopes), list(tools), collab, row.key)
    if errs:
        raise ValidationFailed("Invalid agent definition", details={"errors": errs})
    if row.status == "enabled" and body.collaboration is not None:
        _reject_cycle(db, ctx.tenant_id, row.key, collab.may_delegate_to)
    before = _snapshot(row)
    row.scopes, row.tool_allowlist = list(scopes), list(tools)
    for f in ("name", "description", "role"):
        if getattr(body, f) is not None:
            setattr(row, f, getattr(body, f))
    if body.config is not None:
        row.config = body.config.model_dump(mode="json")
    if body.collaboration is not None:
        row.collaboration = collab.model_dump(mode="json")
    if body.risk_ceiling is not None:
        row.risk_ceiling = body.risk_ceiling.value
    row.version += 1
    db.flush()
    _add_version(db, ctx, row, body.change_note)
    after = _snapshot(row)
    changed = sorted(k for k in after if after[k] != before.get(k) and k != "version")
    audit.record(db, ctx, "agents.update", resource_type="agent", resource_id=row.id,
                 details={"key": row.key, "version": row.version, "changed": changed,
                          "scopes_before": before["scopes"], "scopes_after": after["scopes"]})
    db.flush()
    return _out(row)


def list_versions(db: Session, ctx: AuthContext, id_: uuid.UUID) -> list[AgentVersionOut]:
    _get_row(db, ctx, id_)
    vs = db.execute(select(AgentVersion).where(AgentVersion.agent_id == id_, AgentVersion.tenant_id == ctx.tenant_id)
                    .order_by(AgentVersion.version.desc())).scalars()
    return [AgentVersionOut(agent_id=v.agent_id, version=v.version, snapshot=v.snapshot, change_note=v.change_note,
                            created_by=v.created_by, created_at=v.created_at) for v in vs]


def _reject_cycle(db: Session, tenant_id: uuid.UUID, key: str, targets: list[str]) -> None:
    cycles = find_cycles(_edges(_tenant_rows(db, tenant_id), {key: list(targets)}))
    if cycles:
        raise Conflict("Enabling would create a delegation cycle", code="delegation_cycle",
                       details={"cycles": cycles})


def enable(db: Session, ctx: AuthContext, id_: uuid.UUID) -> AgentOut:
    row = _get_row(db, ctx, id_)
    if row.status == "retired":
        raise Conflict("Retired agents cannot be enabled")
    if row.status != "enabled":
        _reject_cycle(db, ctx.tenant_id, row.key, list(row.collaboration.get("may_delegate_to", [])))
        row.status = "enabled"
        audit.record(db, ctx, "agents.enable", resource_type="agent", resource_id=row.id, details={"key": row.key})
        db.flush()
    return _out(row)


def disable(db: Session, ctx: AuthContext, id_: uuid.UUID) -> AgentOut:
    row = _get_row(db, ctx, id_)
    if row.status == "retired":
        raise Conflict("Retired agents cannot be disabled")
    if row.status != "disabled":
        row.status = "disabled"
        audit.record(db, ctx, "agents.disable", resource_type="agent", resource_id=row.id, details={"key": row.key})
        db.flush()
    return _out(row)


def retire(db: Session, ctx: AuthContext, id_: uuid.UUID) -> None:
    """Soft delete: row, identity and key are kept forever (never reused)."""
    row = _get_row(db, ctx, id_)
    if row.status != "retired":
        row.status = "retired"
        audit.record(db, ctx, "agents.retire", resource_type="agent", resource_id=row.id, details={"key": row.key})
        db.flush()


def list_templates() -> list[AgentTemplateOut]:
    return list(TEMPLATES)


def collaboration_rules(db: Session, ctx: AuthContext) -> CollaborationRulesOut:
    rows = [r for r in _tenant_rows(db, ctx.tenant_id) if r.status == "enabled"]
    rules = {r.key: CollaborationRules(**r.collaboration) for r in sorted(rows, key=lambda r: r.key)}
    edges = _edges(rows)
    pairs = [(a, b) for a in sorted(edges) for b in sorted(edges[a])]
    return CollaborationRulesOut(rules=rules, delegation_edges=pairs, cycles=find_cycles(edges))
