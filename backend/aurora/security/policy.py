"""Pure, deterministic policy engine (no I/O). Same inputs always give the same decision.

Rules:
  1. Malformed action names are denied.
  2. `tool.invoke.<name>` requires <name> on the tool allowlist; other `tool.*` actions are denied.
  3. Among enabled policies whose fnmatch pattern matches, the most specific wins (most literal characters);
     ties break toward the most restrictive decision, then by name.
  4. No matching policy -> deny (default deny).
  5. Safety floors: an `allow` on a CRITICAL action, or on an allowlisted tool of HIGH+ risk, becomes
     `require_approval`. Policies cannot lower the floor.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from ..contracts.common import RiskLevel
from ..contracts.security import Decision
from .risk import ACTION_RE, RISK_ORDER, TOOL_PREFIX, ToolAllowlist, at_least, classify, max_risk

_RESTRICT = {Decision.deny: 2, Decision.require_approval: 1, Decision.allow: 0}


@dataclass(frozen=True)
class PolicySpec:
    id: uuid.UUID | None
    name: str
    pattern: str
    risk: RiskLevel
    decision: Decision
    enabled: bool = True


@dataclass(frozen=True)
class EngineResult:
    decision: Decision
    risk: RiskLevel
    policy_id: uuid.UUID | None = None
    reasons: list[str] = field(default_factory=list)


def specificity(pattern: str) -> int:
    """Literal characters only; a [..] class counts as nothing so it can never out-rank a locked literal."""
    return sum(1 for ch in re.sub(r"\[[^\]]*\]?", "", pattern) if ch not in "*?[]")


def matches(pattern: str, action: str) -> bool:
    return fnmatchcase(action.lower(), pattern.lower())


def evaluate_policies(action: str, policies: list[PolicySpec], tools: ToolAllowlist) -> EngineResult:
    if not isinstance(action, str) or not ACTION_RE.match(action):
        return EngineResult(Decision.deny, RiskLevel.high, None, ["malformed action name"])
    tool_risk: RiskLevel | None = None
    if action.startswith("tool."):
        if not action.startswith(TOOL_PREFIX):
            return EngineResult(Decision.deny, RiskLevel.high, None, [f"unknown tool action '{action}'"])
        name = action[len(TOOL_PREFIX):]
        spec = tools.get(name)
        if spec is None:
            return EngineResult(Decision.deny, RiskLevel.high, None, [f"tool '{name}' is not on the allowlist"])
        tool_risk = spec.risk
    cands = [p for p in policies if p.enabled and matches(p.pattern, action)]
    if not cands:
        base = classify(action)
        return EngineResult(Decision.deny, max_risk(base, tool_risk or RiskLevel.low), None,
                            ["no matching policy (default deny)"])
    cands.sort(key=lambda p: (-specificity(p.pattern), -_RESTRICT[p.decision], p.name))
    p = cands[0]
    risk = max_risk(p.risk, tool_risk or RiskLevel.low)
    if classify(action) == RiskLevel.critical:  # floor lives in the engine: policy rows cannot lower it
        risk = RiskLevel.critical
    decision = p.decision
    reasons = [f"policy '{p.name}' ({p.pattern}) -> {p.decision.value}"]
    if decision == Decision.allow:
        if risk == RiskLevel.critical:
            decision = Decision.require_approval
            reasons.append("critical actions are never auto-allowed")
        elif tool_risk is not None and at_least(tool_risk, RiskLevel.high):
            decision = Decision.require_approval
            reasons.append(f"tool risk {tool_risk.value} requires approval")
    return EngineResult(decision, risk, p.id, reasons)


__all__ = ["PolicySpec", "EngineResult", "evaluate_policies", "specificity", "matches", "RISK_ORDER"]
