"""research_lab contract: projects, papers, citations, notes, comparison, hypotheses with verification separation."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import RequestSchema, Schema
from .research_sources import SourceName, SourceRecord


class VerificationStatus(StrEnum):
    """Never collapse these. Only `verified` has a recorded verification evidence link."""

    verified = "verified"  # independently confirmed with recorded evidence (experiment/replication/human expert review)
    published = "published"  # claimed in a published source; NOT independently verified by AURORA
    hypothesis = "hypothesis"  # a proposal, not tested
    experimental = "experimental"  # under test / preliminary results
    unresolved = "unresolved"  # conflicting evidence or open question


class HypothesisOrigin(StrEnum):
    published = "published"  # taken from a cited paper
    aurora_generated = "aurora_generated"  # produced by an AURORA agent/model: never presented as a finding
    user = "user"


class ProjectStatus(StrEnum):
    active = "active"
    archived = "archived"


class ProjectCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=4000)
    domain: str = Field(default="", max_length=120)
    methodology: str = Field(default="", max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class ProjectUpdate(RequestSchema):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    objective: str | None = Field(default=None, max_length=4000)
    domain: str | None = None
    methodology: str | None = Field(default=None, max_length=4000)
    status: ProjectStatus | None = None
    tags: list[str] | None = None


class ProjectOut(Schema):
    id: uuid.UUID
    title: str
    objective: str
    domain: str
    methodology: str
    status: ProjectStatus
    tags: list[str]
    paper_count: int = 0
    hypothesis_count: int = 0
    note_count: int = 0
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class PaperCreate(RequestSchema):
    """Manual entry. Provide at least a title; fields the source did not give stay empty (never invented)."""

    title: str = Field(min_length=1, max_length=500)
    authors: list[str] = Field(default_factory=list, max_length=100)
    abstract: str = Field(default="", max_length=20_000)
    published_date: date | None = None
    doi: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=1000)
    venue: str | None = None
    license: str | None = None
    source: SourceName | None = None
    external_id: str | None = None


class PaperImportIn(RequestSchema):
    """Import records obtained from research_sources (the server re-fetches by id; client-supplied bodies are not trusted)."""

    items: list[tuple[SourceName, str]] = Field(min_length=1, max_length=50)  # [(source, external_id)]


class PaperOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    authors: list[str]
    abstract: str
    published_date: date | None
    doi: str | None
    url: str | None
    venue: str | None
    license: str | None
    source: SourceName | None
    external_id: str | None
    attribution: str = ""
    verification: VerificationStatus = VerificationStatus.published  # a paper's claims are `published`, never `verified`
    retrieved_at: datetime | None = None
    added_by: uuid.UUID
    created_at: datetime


class CitationCreate(RequestSchema):
    citing_paper_id: uuid.UUID
    cited_paper_id: uuid.UUID
    context: str | None = Field(default=None, max_length=1000)


class CitationOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    citing_paper_id: uuid.UUID
    cited_paper_id: uuid.UUID
    context: str | None
    created_at: datetime


class NoteCreate(RequestSchema):
    body: str = Field(min_length=1, max_length=20_000)
    paper_id: uuid.UUID | None = None
    hypothesis_id: uuid.UUID | None = None


class NoteUpdate(RequestSchema):
    body: str = Field(min_length=1, max_length=20_000)


class NoteOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    paper_id: uuid.UUID | None
    hypothesis_id: uuid.UUID | None
    body: str
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CompareIn(RequestSchema):
    paper_ids: list[uuid.UUID] = Field(min_length=2, max_length=10)


class ComparisonRow(Schema):
    field: str  # title | authors | published_date | venue | license | doi | abstract_overlap
    values: dict[str, Any]  # paper id -> value
    agree: bool | None = None  # None = not comparable


class ComparisonOut(Schema):
    paper_ids: list[uuid.UUID]
    rows: list[ComparisonRow]
    shared_terms: list[str]  # computed lexically from abstracts (rule-based, not semantic)
    notes: list[str]


class EvidenceLink(Schema):
    kind: str  # paper | experiment | simulation | note | review
    ref: str  # id in the owning module
    description: str = ""


class HypothesisCreate(RequestSchema):
    statement: str = Field(min_length=3, max_length=2000)
    origin: HypothesisOrigin = HypothesisOrigin.user
    rationale: str = Field(default="", max_length=4000)
    source_paper_id: uuid.UUID | None = None  # required when origin == published
    generated_by_agent: str | None = None  # set when origin == aurora_generated


class HypothesisStatusIn(RequestSchema):
    status: VerificationStatus
    note: str = Field(default="", max_length=2000)
    evidence: list[EvidenceLink] = Field(default_factory=list)  # `verified` requires >= 1 non-paper evidence link


class HypothesisOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    statement: str
    origin: HypothesisOrigin
    status: VerificationStatus
    rationale: str
    source_paper_id: uuid.UUID | None
    generated_by_agent: str | None
    evidence: list[EvidenceLink]
    status_history: list[dict[str, Any]]
    reviewed_by: uuid.UUID | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class SearchAndAddIn(RequestSchema):
    query: str = Field(min_length=1, max_length=500)
    sources: list[SourceName] = Field(default_factory=lambda: list(SourceName))
    limit: int = Field(default=5, ge=1, le=25)


class SearchPreviewOut(Schema):
    records: list[SourceRecord]
    errors: list[dict[str, Any]]


class ReviewRequestOut(Schema):
    review_item_id: uuid.UUID
    status: str
