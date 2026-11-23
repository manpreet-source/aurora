"""Pure mapping of registry events / audit rows to NotificationEnvelope (no DB access)."""

from __future__ import annotations

import uuid
from typing import Any

from ..contracts.notifications import NotificationEnvelope, NotificationKind, Severity

# Permission whose holders receive an envelope that has no explicit user_id.
KIND_PERMISSION: dict[NotificationKind, str | None] = {
    NotificationKind.approval_requested: "security:approve",
    NotificationKind.approval_decided: None,
    NotificationKind.task_failed: "tasks:manage",
    NotificationKind.security_finding: "security:read",
    NotificationKind.learning_report: "learning:read",
    NotificationKind.evolution_proposal: "evolution:review",
    NotificationKind.review_requested: "collab:review",
    NotificationKind.backup: "backups:read",
    NotificationKind.system: None,
    NotificationKind.password_reset: None,
}

AUDIT_ACTIONS = frozenset({"security.approval.request", "security.approval.approve", "security.approval.reject",
                           "task.fail", "security.action.denied", "security.scan.blocked", "security.stop.engage",
                           "learning.report.create"})


def _uid(v: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(v)) if v else None
    except ValueError:
        return None


def _s(v: Any, n: int = 200) -> str:
    return str(v)[:n] if v is not None else ""


def from_event(name: str, p: dict[str, Any]) -> NotificationEnvelope | None:
    """Payload ids are strings; no secrets. Unknown/uninteresting events yield None."""
    ref = _s(p.get("approval_id") or p.get("task_id") or p.get("finding_id") or p.get("report_id")
             or p.get("proposal_id") or p.get("review_id") or p.get("backup_id") or p.get("release_id")) or None
    if name == "approval.requested":
        return NotificationEnvelope(kind=NotificationKind.approval_requested, severity=Severity.warning,
                                    title=f"Approval requested: {_s(p.get('action'), 120) or 'action'}",
                                    body=f"Risk: {_s(p.get('risk') or p.get('risk_level')) or 'unknown'}",
                                    link="/security", source_module="security", source_ref=ref)
    if name == "approval.decided":
        decision = _s(p.get("decision") or p.get("status")) or "decided"
        return NotificationEnvelope(kind=NotificationKind.approval_decided, title=f"Approval {decision}",
                                    body=_s(p.get("action"), 200), link="/security", source_module="security",
                                    source_ref=f"{ref}:{decision}" if ref else None,
                                    user_id=_uid(p.get("requested_by") or p.get("user_id")))
    if name == "task.failed":
        return NotificationEnvelope(kind=NotificationKind.task_failed, severity=Severity.warning,
                                    title=f"Task failed: {_s(p.get('kind'), 100) or 'task'}",
                                    body=_s(p.get("error"), 300), link="/task-history", source_module="tasks",
                                    source_ref=f"{_s(p.get('task_id'))}:{p.get('attempt', 1)}" if p.get("task_id") else None,
                                    user_id=_uid(p.get("user_id") or p.get("created_by")))
    if name == "security.finding":
        sev = _s(p.get("severity")).lower()
        return NotificationEnvelope(kind=NotificationKind.security_finding,
                                    severity=Severity(sev) if sev in Severity._value2member_map_ else Severity.warning,
                                    title="Security finding", body=_s(p.get("summary") or p.get("rules"), 300),
                                    link="/security", source_module="security", source_ref=ref)
    if name == "learning.report_created":
        return NotificationEnvelope(kind=NotificationKind.learning_report,
                                    title=f"Learning report ready: {_s(p.get('kind'), 40)}".rstrip(": "),
                                    link="/learning", source_module="learning_reports", source_ref=ref)
    if name == "evolution.proposal_created":
        return NotificationEnvelope(kind=NotificationKind.evolution_proposal, title="New improvement proposal",
                                    link="/self-improvement", source_module="evo_pipeline", source_ref=ref)
    if name == "review.requested":
        return NotificationEnvelope(kind=NotificationKind.review_requested, title="Review requested",
                                    body=_s(p.get("kind"), 80), link="/agents", source_module="collab", source_ref=ref)
    if name == "backup.completed":
        return NotificationEnvelope(kind=NotificationKind.backup, title="Backup completed",
                                    body=_s(p.get("status"), 80), source_module="backups", source_ref=ref)
    if name == "release.rolled_back":
        return NotificationEnvelope(kind=NotificationKind.system, severity=Severity.warning,
                                    title="A release was rolled back", link="/self-improvement", source_module="evo_release",
                                    source_ref=ref)
    return None


def from_audit(action: str, outcome: str, resource_id: str | None, actor_id: uuid.UUID | None, seq: int,
               d: dict[str, Any]) -> NotificationEnvelope | None:
    """Audit rows written by Phase 1 modules (which do not emit registry events)."""
    ref = resource_id or f"audit:{seq}"
    if action == "security.approval.request" and outcome == "success":
        return NotificationEnvelope(kind=NotificationKind.approval_requested, severity=Severity.warning,
                                    title=f"Approval requested: {_s(d.get('action'), 120) or 'action'}",
                                    body=f"Risk: {_s(d.get('risk')) or 'unknown'}", link="/security",
                                    source_module="security", source_ref=ref)
    if action in ("security.approval.approve", "security.approval.reject") and outcome == "success":
        decision = action.rsplit(".", 1)[1] + "d" if action.endswith("approve") else "rejected"
        return NotificationEnvelope(kind=NotificationKind.approval_decided, title=f"Approval {decision}",
                                    body=_s(d.get("action"), 200), link="/security", source_module="security",
                                    source_ref=f"{ref}:{decision}", user_id=_uid(d.get("requested_by")))
    if action == "task.fail":
        return NotificationEnvelope(kind=NotificationKind.task_failed, severity=Severity.warning,
                                    title=f"Task failed: {_s(d.get('kind'), 100) or 'task'}", body=_s(d.get("error"), 300),
                                    link="/task-history", source_module="tasks", source_ref=f"{ref}:{d.get('attempt', 1)}",
                                    user_id=actor_id)
    if action in ("security.action.denied", "security.scan.blocked"):
        return NotificationEnvelope(kind=NotificationKind.security_finding, severity=Severity.warning,
                                    title="Action denied" if action.endswith("denied") else "Untrusted content blocked",
                                    body=_s(d.get("action") or d.get("rules"), 300), link="/security",
                                    source_module="security", source_ref=f"audit:{seq}")
    if action == "security.stop.engage":
        return NotificationEnvelope(kind=NotificationKind.security_finding, severity=Severity.critical,
                                    title="STOP switch engaged", body=_s(d.get("scope")), link="/security",
                                    source_module="security", source_ref=f"audit:{seq}")
    if action == "learning.report.create":
        return NotificationEnvelope(kind=NotificationKind.learning_report, title="Learning report ready",
                                    link="/learning", source_module="learning_reports", source_ref=ref)
    return None
