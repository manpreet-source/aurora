"""Config release targets. Every target refuses keys under FORBIDDEN_TARGET_PREFIXES."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..contracts.evo_release import FORBIDDEN_TARGET_PREFIXES, ConfigTarget
from ..errors import Forbidden, ValidationFailed


def is_forbidden(key: str) -> bool:
    k = key.strip().lower()
    # Prefixes end in "." (e.g. "security."): also match the bare name ("security") so a key without a dot cannot slip by.
    return any(k.startswith(p) or k == p.rstrip(".") for p in FORBIDDEN_TARGET_PREFIXES)


def _walk_keys(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, dict):
        for k, v in value.items():
            out.append(str(k))
            out.extend(_walk_keys(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(_walk_keys(v))
    return out


def check_not_forbidden(key: str, value: dict[str, Any] | None = None) -> None:
    """Raise Forbidden if the key (or any nested value key) addresses security/permission/approval/stop/audit config."""
    bad = [key] if is_forbidden(key) else []
    bad += [k for k in _walk_keys(value or {}) if is_forbidden(k)]
    if bad:
        raise Forbidden("This configuration area can never be modified by a release", code="forbidden_target",
                        details={"keys": bad[:5]})


_AGENT_KEY = re.compile(r"^agent:([a-z][a-z0-9_]{1,47})\.system_prompt$")
_GATEWAY_ALIASES = {"default_temperature": "temperature", "default_max_tokens": "max_tokens"}


class AgentPromptTarget:
    target = ConfigTarget.agent_prompt

    def validate(self, key: str, value: dict[str, Any]) -> list[str]:
        if is_forbidden(key) or any(is_forbidden(k) for k in _walk_keys(value)):
            return ["forbidden target"]
        errs: list[str] = []
        if not _AGENT_KEY.match(key):
            errs.append("key must be agent:<key>.system_prompt")
        if set(value) != {"system_prompt"}:
            errs.append("value must be exactly {system_prompt}")
        elif not isinstance(value["system_prompt"], str) or not 1 <= len(value["system_prompt"]) <= 8000:
            errs.append("system_prompt must be a string of 1..8000 chars")
        return errs

    def read(self, db: Session, ctx: AuthContext, key: str) -> dict[str, Any] | None:
        from ..agent_registry import service as agents

        m = _AGENT_KEY.match(key)
        a = agents.get_by_key(db, ctx.tenant_id, m.group(1)) if m else None
        if a is None or a.status == "retired":
            return None
        return {"system_prompt": a.config.system_prompt}

    def apply(self, db: Session, ctx: AuthContext, key: str, value: dict[str, Any]) -> None:
        from ..agent_registry import service as agents
        from ..contracts.agent_registry import AgentUpdate

        check_not_forbidden(key, value)
        m = _AGENT_KEY.match(key)
        a = agents.get_by_key(db, ctx.tenant_id, m.group(1)) if m else None
        if a is None:
            raise ValidationFailed("Unknown agent for release target")
        cfg = a.config.model_copy(update={"system_prompt": value["system_prompt"]})
        agents.update_agent(db, ctx, a.id, AgentUpdate(config=cfg, change_note="evo_release config version"))


class RoutingPolicyTarget:
    target = ConfigTarget.routing_policy
    _fields = {"strategy", "default_model_id", "preference", "allow_simulated_fallback"}

    def validate(self, key: str, value: dict[str, Any]) -> list[str]:
        from ..contracts.gateway import RoutingPolicyUpdate

        if is_forbidden(key) or any(is_forbidden(k) for k in _walk_keys(value)):
            return ["forbidden target"]
        errs: list[str] = []
        if key != "routing.policy":
            errs.append("key must be routing.policy")
        if not value or not set(value) <= self._fields:
            errs.append(f"value fields must be a non-empty subset of {sorted(self._fields)}")
            return errs
        try:
            RoutingPolicyUpdate(**value)
        except Exception as exc:  # noqa: BLE001
            errs.append(f"invalid routing policy value: {type(exc).__name__}")
        return errs

    def read(self, db: Session, ctx: AuthContext, key: str) -> dict[str, Any] | None:
        from ..gateway_routing import service as routing

        if key != "routing.policy":
            return None
        return routing.get_policy(db, ctx).model_dump(mode="json")

    def apply(self, db: Session, ctx: AuthContext, key: str, value: dict[str, Any]) -> None:
        from ..contracts.gateway import RoutingPolicyUpdate
        from ..gateway_routing import service as routing

        check_not_forbidden(key, value)
        routing.update_policy(db, ctx, RoutingPolicyUpdate(**value))


class GatewayDefaultsTarget:
    """Default temperature / max_tokens. Served through the ActiveConfigReader only (the tenant-settings store belongs
    to another module), so `read` reports no underlying value and `apply` writes nothing else."""

    target = ConfigTarget.gateway_defaults
    key = "gateway.defaults"

    def validate(self, key: str, value: dict[str, Any]) -> list[str]:
        if is_forbidden(key) or any(is_forbidden(k) for k in _walk_keys(value)):
            return ["forbidden target"]
        errs: list[str] = []
        if key != self.key:
            errs.append(f"key must be {self.key}")
        if not value or not set(value) <= {"temperature", "max_tokens"}:
            return [*errs, "value fields must be a non-empty subset of {temperature, max_tokens}"]
        t, n = value.get("temperature"), value.get("max_tokens")
        if "temperature" in value and (isinstance(t, bool) or not isinstance(t, int | float) or not 0 <= t <= 2):
            errs.append("temperature must be 0..2")
        if "max_tokens" in value and (isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 32000):
            errs.append("max_tokens must be an int 1..32000")
        return errs

    def read(self, db: Session, ctx: AuthContext, key: str) -> dict[str, Any] | None:
        return {}

    def apply(self, db: Session, ctx: AuthContext, key: str, value: dict[str, Any]) -> None:
        check_not_forbidden(key, value)


def resolve_target(proposal_target: str, kind: str, change: dict[str, Any]) -> tuple[ConfigTarget, str, dict[str, Any]]:
    """Map an evo_pipeline proposal (target string + kind + change) to (ConfigTarget, key, normalised value)."""
    check_not_forbidden(proposal_target, change)
    t = proposal_target.strip()
    if _AGENT_KEY.match(t) and kind == "prompt":
        return ConfigTarget.agent_prompt, t, dict(change)
    if t == "routing.policy" and kind == "routing":
        return ConfigTarget.routing_policy, t, dict(change)
    if t in ("gateway.defaults", "gateway.default_temperature", "gateway.default_max_tokens") and kind == "config":
        return ConfigTarget.gateway_defaults, GatewayDefaultsTarget.key, {_GATEWAY_ALIASES.get(k, k): v for k, v in change.items()}
    raise ValidationFailed("Proposal target/kind is not a releasable config target", details={"target": t, "kind": kind})


TARGETS: dict[ConfigTarget, Any] = {
    ConfigTarget.agent_prompt: AgentPromptTarget(),
    ConfigTarget.routing_policy: RoutingPolicyTarget(),
    ConfigTarget.gateway_defaults: GatewayDefaultsTarget(),
}


def get_target(t: ConfigTarget) -> Any:
    from ..registry import get_plugin

    plugin = get_plugin("config_release_target", t.value)
    return plugin if plugin is not None else TARGETS[t]
