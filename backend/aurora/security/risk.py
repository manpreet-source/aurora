"""Risk ordering, default classification and the tool allowlist (unknown tools are denied)."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from fnmatch import fnmatchcase

from ..contracts.common import RiskLevel

RISK_ORDER: dict[RiskLevel, int] = {RiskLevel.low: 0, RiskLevel.medium: 1, RiskLevel.high: 2, RiskLevel.critical: 3}

ACTION_RE = re.compile(r"^[a-z0-9_][a-z0-9_.:\-]{0,159}$")
TOOL_NAME_RE = re.compile(r"^[a-z0-9_][a-z0-9_\-]{0,63}$")
TOOL_PREFIX = "tool.invoke."


def max_risk(*levels: RiskLevel) -> RiskLevel:
    return max(levels, key=lambda r: RISK_ORDER[r])


def at_least(level: RiskLevel, floor: RiskLevel) -> bool:
    return RISK_ORDER[level] >= RISK_ORDER[floor]


# Heuristic classification used when no policy matches (the decision is still deny; this labels the risk).
_DEFAULT_CLASSES: tuple[tuple[str, RiskLevel], ...] = (
    ("code.exec.*", RiskLevel.critical),
    ("system.shell.*", RiskLevel.critical),
    ("*.exec*", RiskLevel.critical),
    ("*.shell*", RiskLevel.critical),
    ("security.*", RiskLevel.high),
    ("network.external.*", RiskLevel.high),
    ("*.purge*", RiskLevel.high),
    ("*.delete*", RiskLevel.high),
    ("*.export*", RiskLevel.high),
    ("tool.*", RiskLevel.high),
    ("*.write*", RiskLevel.medium),
    ("*.create*", RiskLevel.medium),
    ("*.update*", RiskLevel.medium),
    ("task.run.*", RiskLevel.medium),
)


def classify(action: str) -> RiskLevel:
    """Deterministic default risk for an action name: highest matching class, else LOW."""
    a = action.lower()
    hits = [lvl for pat, lvl in _DEFAULT_CLASSES if fnmatchcase(a, pat)]
    return max_risk(RiskLevel.low, *hits)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    risk: RiskLevel
    description: str = ""


class ToolAllowlist:
    """Explicit registry of invocable tools. A tool that is not registered is denied, whatever any policy says."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._lock = threading.Lock()

    def register(self, name: str, risk: RiskLevel, description: str = "") -> ToolSpec:
        if not TOOL_NAME_RE.match(name):
            raise ValueError(f"invalid tool name: {name!r}")
        spec = ToolSpec(name, RiskLevel(risk), description)
        with self._lock:
            self._tools[name] = spec
        return spec

    def unregister(self, name: str) -> None:
        with self._lock:
            self._tools.pop(name, None)

    def get(self, name: str) -> ToolSpec | None:
        with self._lock:
            return self._tools.get(name)

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._tools)

    def clear(self) -> None:
        with self._lock:
            self._tools.clear()


# Process-wide allowlist; modules that expose tools register them at install time.
tool_allowlist = ToolAllowlist()
