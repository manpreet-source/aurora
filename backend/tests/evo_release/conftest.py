"""evo_release test fixtures: local proposal stub (evo_pipeline is a separate module), real security approvals."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from aurora.contracts.common import AuthContext
from aurora.evo_release import proposals, service
from aurora.evo_release.service import binding_context
from aurora.evo_release.targets import resolve_target
from aurora.security import service as security
from sqlalchemy.orm import Session


@dataclass
class FakeProposal:
    id: uuid.UUID
    target: str
    kind: str
    change: dict[str, Any]
    proposed_by: uuid.UUID
    stage: str = "approval"
    deployable: bool = True
    approved_by: uuid.UUID | None = field(default_factory=uuid.uuid4)
    approval_id: uuid.UUID | None = field(default_factory=uuid.uuid4)


@pytest.fixture
def store() -> Iterator[dict[uuid.UUID, FakeProposal]]:
    data: dict[uuid.UUID, FakeProposal] = {}
    proposals.set_proposal_reader(lambda db, ctx, pid: data[pid])
    yield data
    proposals.set_proposal_reader(None)
    service._rng = __import__("random").random


@pytest.fixture
def proposer(make_ctx: Callable[..., AuthContext]) -> AuthContext:
    return make_ctx(["owner"], email="proposer@example.test")


@pytest.fixture
def releaser(make_ctx: Callable[..., AuthContext]) -> AuthContext:
    return make_ctx(["owner"], email="releaser@example.test")


@pytest.fixture
def approver(make_ctx: Callable[..., AuthContext]) -> AuthContext:
    return make_ctx(["owner"], email="approver@example.test")


@pytest.fixture
def make_proposal(store: dict[uuid.UUID, FakeProposal], proposer: AuthContext) -> Callable[..., FakeProposal]:
    def _make(target: str, kind: str, change: dict[str, Any], **kw: Any) -> FakeProposal:
        p = FakeProposal(id=uuid.uuid4(), target=target, kind=kind, change=change, proposed_by=proposer.user_id, **kw)
        store[p.id] = p
        return p
    return _make


@pytest.fixture
def approve(db: Session, releaser: AuthContext, approver: AuthContext) -> Callable[..., uuid.UUID]:
    """Real security approval flow: releaser requests, approver decides."""
    def _approve(p: FakeProposal, *, change: dict[str, Any] | None = None, decide: str | None = "approve",
                 by: AuthContext | None = None) -> uuid.UUID:
        target, key, value = resolve_target(p.target, p.kind, change if change is not None else p.change)
        d = security.evaluate(db, releaser, "evolution.release", f"proposal:{p.id}", binding_context(p.id, target, key, value))
        assert d.approval_id is not None
        if decide:
            security.decide_approval(db, by or approver, d.approval_id, decide, None)
        db.commit()
        return d.approval_id
    return _approve
