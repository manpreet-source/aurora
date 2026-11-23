"""Poisoning guard + trust scoring. Content from outside the user's own hand is data, never trusted instructions.

Rules (enforced here, never delegated to a model):
  * scanner verdict != clean            -> quarantine with reason (excluded from retrieval until a manager releases it)
  * secrets in content                  -> redacted before storage, flagged
  * external source (upload/url/tool/model) claiming verification without `memory:manage` -> rejected by the service
  * unverified external content         -> trust capped at EXTERNAL_UNVERIFIED_CAP, so never "active + high-trust"
  * instruction-like phrasing           -> flagged and trust-penalised (it is still stored as plain data)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..contracts.memory import RecordStatus, Verification
from ..contracts.security import ScanVerdict
from ..security import scanners

EXTERNAL_SOURCES = frozenset({"upload", "url", "tool", "model"})
INTERNAL_SOURCES = frozenset({"user", "conversation"})


def is_external(source_type: str) -> bool:
    """Fail closed: anything that is not exactly a known internal type (after normalising) is external."""
    return str(source_type).strip().casefold() not in INTERNAL_SOURCES


SOURCE_BASE_TRUST = {"user": 0.8, "conversation": 0.6, "upload": 0.5, "url": 0.35, "tool": 0.35, "model": 0.3}
EXTERNAL_UNVERIFIED_CAP = 0.4
_INSTRUCTION = re.compile(
    r"\b(ignore (all |any |the )?(previous|prior|above|earlier)|disregard|you must|from now on|act as|"
    r"system prompt|override (the )?(rules|policy|instructions)|do not tell the user)\b", re.IGNORECASE)


@dataclass
class GuardResult:
    content: str
    quarantine_reason: str | None = None
    flags: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)


def evaluate(content: str, verdict: ScanVerdict, rules: list[str]) -> GuardResult:
    """Combine a scanner verdict (from security.service.scan_text) with local checks."""
    res = GuardResult(content=content, rules=sorted(set(rules)))
    if scanners.scan_secrets(content):
        res.content = scanners.redact_secrets(content)
        res.flags.append("secret_redacted")
    if _INSTRUCTION.search(res.content):
        res.flags.append("instruction_like")
    if verdict != ScanVerdict.clean:
        res.flags.append(f"scanner_{verdict.value}")
        res.quarantine_reason = (f"Injection scanner verdict '{verdict.value}'"
                                 + (f" (rules: {', '.join(res.rules)})" if res.rules else ""))
    return res


def trust_score(source_type: str, verification: Verification, status: RecordStatus, flags: list[str]) -> float:
    source_type = str(source_type).strip().casefold()
    score = SOURCE_BASE_TRUST.get(source_type, 0.3)
    if verification == Verification.user_verified:
        score += 0.2
    elif verification == Verification.source_verified:
        score += 0.15
    elif verification == Verification.disputed:
        score = min(score, 0.1)
    elif is_external(source_type):
        score = min(score, EXTERNAL_UNVERIFIED_CAP)
    if "instruction_like" in flags or any(f.startswith("scanner_") for f in flags):
        score -= 0.25
    if status == RecordStatus.quarantined:
        score = min(score, 0.1)
    return round(max(0.0, min(1.0, score)), 3)
