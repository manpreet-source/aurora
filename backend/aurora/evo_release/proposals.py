"""Read access to evo_pipeline proposals (owned by another module) behind a small seam."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from types import SimpleNamespace
from typing import Any

from sqlalchemy.orm import Session

from ..contracts.common import AuthContext
from ..errors import Conflict, Unavailable


@dataclass(frozen=True)
class ProposalView:
    id: uuid.UUID
    stage: str
    kind: str
    target: str
    change: dict[str, Any]
    deployable: bool
    proposed_by: uuid.UUID
    approved_by: uuid.UUID | None
    approval_id: uuid.UUID | None
    release_id: uuid.UUID | None = None


ProposalReader = Callable[[Session, AuthContext, uuid.UUID], Any]
_reader: ProposalReader | None = None


def set_proposal_reader(fn: ProposalReader | None) -> None:
    """Override how proposals are read (tests / alternative providers). None restores the evo_pipeline default."""
    global _reader
    _reader = fn


def _val(x: Any) -> Any:
    return x.value if isinstance(x, Enum) else x


def load_proposal(db: Session, ctx: AuthContext, proposal_id: uuid.UUID) -> ProposalView:
    reader = _reader
    if reader is None:
        try:
            from ..evo_pipeline import service as pipeline

            def reader(db: Session, ctx: AuthContext, pid: uuid.UUID) -> Any:  # noqa: F811
                p = pipeline.get(db, ctx, pid)
                if pipeline.proposal_hash(p) != p.proposal_hash:
                    raise Conflict("Proposal content changed after approval")
                # The ORM row has no `deployable`; derive it exactly as evo_pipeline.service.out() does.
                return SimpleNamespace(id=p.id, stage=p.stage, kind=p.kind, target=p.target, change=p.change,
                                       deployable=pipeline.CandidateKind(p.kind) in pipeline.DEPLOYABLE_KINDS,
                                       proposed_by=p.proposed_by, approved_by=p.approved_by,
                                       approval_id=p.approval_id, release_id=p.release_id)
        except ImportError as exc:
            raise Unavailable("evo_pipeline is not available; proposals cannot be read",
                              details={"availability": "unavailable"}) from exc
    p = reader(db, ctx, proposal_id)
    return ProposalView(id=p.id, stage=str(_val(p.stage)), kind=str(_val(p.kind)), target=p.target,
                        change=dict(p.change), deployable=bool(p.deployable), proposed_by=p.proposed_by,
                        approved_by=p.approved_by, approval_id=p.approval_id,
                        release_id=getattr(p, "release_id", None))


def report(db: Session, ctx: AuthContext, proposal_id: uuid.UUID, event: str, release_id: uuid.UUID | None = None,
           reason: str = "rolled back") -> None:
    """Tell evo_pipeline about release progress (deployed/monitoring/completed/rolled_back). With a custom proposal
    reader installed the proposal may not exist in the pipeline (NotFound => nothing to update); any other error,
    e.g. an illegal stage transition, still propagates."""
    from ..errors import NotFound

    try:
        _report(db, ctx, proposal_id, event, release_id, reason)
    except NotFound:
        if _reader is None:
            raise


def _report(db: Session, ctx: AuthContext, proposal_id: uuid.UUID, event: str, release_id: uuid.UUID | None,
            reason: str) -> None:
    from ..evo_pipeline import service as pipeline

    if event == "deployed" and release_id is not None:
        pipeline.mark_deployed(db, ctx, proposal_id, release_id)
    elif event == "monitoring":
        pipeline.mark_monitoring(db, ctx, proposal_id)
    elif event == "completed":
        if pipeline.get(db, ctx, proposal_id).stage == "deployment":
            pipeline.mark_monitoring(db, ctx, proposal_id)
        pipeline.mark_completed(db, ctx, proposal_id)
    elif event == "rolled_back":
        pipeline.mark_rolled_back(db, ctx, proposal_id, reason[:200])
