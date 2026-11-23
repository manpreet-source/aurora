"""knowledge_graph contract: entities, relationships, evidence/provenance, traversal. Neo4j = interface only (unavailable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class EntityStatus(StrEnum):
    asserted = "asserted"  # created by a human
    extracted = "extracted"  # machine-extracted, unreviewed
    reviewed = "reviewed"
    disputed = "disputed"


class EvidenceRef(Schema):
    source_type: str  # memory | paper | document_chunk | note | user
    source_id: str
    quote: str | None = Field(default=None, max_length=500)


class EntityCreate(RequestSchema):
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(default="concept", max_length=60)  # person | organisation | concept | method | dataset | paper | ...
    description: str = Field(default="", max_length=4000)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=20)
    properties: dict[str, Any] = Field(default_factory=dict)


class EntityUpdate(RequestSchema):
    description: str | None = Field(default=None, max_length=4000)
    aliases: list[str] | None = None
    status: EntityStatus | None = None
    properties: dict[str, Any] | None = None


class EntityOut(Schema):
    id: uuid.UUID
    name: str
    type: str
    description: str
    aliases: list[str]
    status: EntityStatus
    evidence: list[EvidenceRef]
    properties: dict[str, Any]
    extraction_method: str  # manual | rules | model
    confidence: float | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime


class RelationshipCreate(RequestSchema):
    source_id: uuid.UUID
    target_id: uuid.UUID
    type: str = Field(min_length=1, max_length=60)  # e.g. cites, mentions, related_to, supports, contradicts
    evidence: list[EvidenceRef] = Field(min_length=1, max_length=20)  # a relationship without evidence is rejected
    weight: float = Field(default=1.0, ge=0, le=1)


class RelationshipOut(Schema):
    id: uuid.UUID
    source_id: uuid.UUID
    target_id: uuid.UUID
    type: str
    evidence: list[EvidenceRef]
    weight: float
    status: EntityStatus
    extraction_method: str
    created_at: datetime


class NeighbourhoodOut(Schema):
    center: EntityOut
    depth: int
    nodes: list[EntityOut]
    edges: list[RelationshipOut]
    truncated: bool = False


class PathOut(Schema):
    found: bool
    length: int | None = None
    nodes: list[EntityOut] = Field(default_factory=list)
    edges: list[RelationshipOut] = Field(default_factory=list)


class ExtractIn(RequestSchema):
    source_type: str = Field(pattern="^(memory|paper|text)$")
    source_ids: list[str] = Field(default_factory=list, max_length=200)
    text: str | None = Field(default=None, max_length=100_000)
    mode: str = Field(default="rules", pattern="^(rules|model)$")  # `model` needs a real provider; else unavailable error


class ExtractOut(Schema):
    mode_used: str
    entities_created: int
    relationships_created: int
    skipped: int
    warnings: list[str] = Field(default_factory=list)


class GraphExportOut(Schema):
    """Shape for the UI: nodes/links with stable ids; `truncated` when capped at `limit`."""

    nodes: list[dict[str, Any]]  # {id, label, type, status, degree}
    links: list[dict[str, Any]]  # {id, source, target, type, weight}
    truncated: bool
    counts: dict[str, int]


class GraphBackendOut(Schema):
    name: str  # sql | neo4j
    availability: Availability
    detail: str


class GraphStatsOut(Schema):
    entities: int
    relationships: int
    by_type: dict[str, int]
    by_status: dict[str, int]
