"""innovation contract: Idea -> ... -> Approved Release. Generated code runs ONLY via the sandbox contract; release
requires human approval and never deploys anything."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema


class IdeaStage(StrEnum):
    idea = "idea"
    feasibility = "feasibility"
    research = "research"
    design = "design"
    prototype = "prototype"
    testing = "testing"
    evaluation = "evaluation"
    human_review = "human_review"
    approved_release = "approved_release"
    rejected = "rejected"
    archived = "archived"


STAGE_ORDER: tuple[IdeaStage, ...] = (
    IdeaStage.idea, IdeaStage.feasibility, IdeaStage.research, IdeaStage.design, IdeaStage.prototype,
    IdeaStage.testing, IdeaStage.evaluation, IdeaStage.human_review, IdeaStage.approved_release,
)


class ArtifactKind(StrEnum):
    note = "note"
    design = "design"
    code = "code"
    tests = "tests"
    report = "report"
    data = "data"


class IdeaCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=8000)
    domain: str = Field(default="", max_length=120)
    generated_by_agent: str | None = None


class IdeaOut(Schema):
    id: uuid.UUID
    title: str
    description: str
    domain: str
    stage: IdeaStage
    generated_by_agent: str | None
    artifact_count: int = 0
    sandbox_run_ids: list[uuid.UUID] = Field(default_factory=list)
    last_test_passed: bool | None = None
    evaluation: dict[str, Any] | None = None
    reviewed_by: uuid.UUID | None = None
    release_record_id: uuid.UUID | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class AdvanceIn(RequestSchema):
    to_stage: IdeaStage
    notes: str = Field(default="", max_length=4000)
    evaluation: dict[str, Any] | None = None  # for `evaluation`: structured criteria + scores supplied/derived (recorded verbatim)


class ArtifactCreate(RequestSchema):
    kind: ArtifactKind
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(max_length=500_000)
    language: str | None = None


class ArtifactOut(Schema):
    id: uuid.UUID
    idea_id: uuid.UUID
    kind: ArtifactKind
    name: str
    language: str | None
    size: int
    sha256: str
    object_id: uuid.UUID | None  # object_storage reference for large/binary content
    created_by: uuid.UUID
    created_at: datetime


class PrototypeRunIn(RequestSchema):
    code_artifact_id: uuid.UUID
    tests_artifact_id: uuid.UUID | None = None
    isolation: str = Field(default="best_effort", pattern="^(best_effort|strict)$")
    approval_id: uuid.UUID | None = None


class ReviewDecisionIn(RequestSchema):
    decision: str = Field(pattern="^(approve|reject)$")
    note: str = Field(min_length=3, max_length=4000)
    approval_id: uuid.UUID | None = None  # security approval for `innovation.release`; reviewer != idea creator


class ReleaseRecordOut(Schema):
    """A RECORD that a human approved the idea for release. It deploys nothing."""

    id: uuid.UUID
    idea_id: uuid.UUID
    approved_by: uuid.UUID
    note: str
    artifact_hashes: dict[str, str]
    deploys_nothing: bool = True
    created_at: datetime
