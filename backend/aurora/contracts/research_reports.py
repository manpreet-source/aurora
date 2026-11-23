"""research_reports contract: reports generated ONLY from stored records; citation-integrity check; md + PDF export."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import Field

from .common import RequestSchema, Schema

REPORT_SECTIONS: tuple[str, ...] = (
    "objective", "sources", "publication_details", "methodology", "setup", "results", "limitations", "confidence",
    "unresolved_questions",
)


class ReportStatus(StrEnum):
    generated = "generated"
    integrity_failed = "integrity_failed"  # contains a citation that is not in stored sources: NOT exportable as final
    empty = "empty"  # project had no stored records to report on


class ReportCreate(RequestSchema):
    project_id: uuid.UUID
    title: str | None = Field(default=None, max_length=200)
    experiment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)  # results come from stored experiment runs
    simulation_run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class ReportSection(Schema):
    key: str  # one of REPORT_SECTIONS
    title: str
    markdown: str
    record_refs: list[str]  # stored records this section was built from ("paper:<id>", "experiment:<id>", ...)
    empty: bool = False  # True: nothing stored for this section; the text says so explicitly


class CitationCheckOut(Schema):
    ok: bool
    checked: int
    unknown_citations: list[str]  # cited keys/DOIs/ids not present in stored sources
    detail: str = ""


class ReportOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    status: ReportStatus
    sections: list[ReportSection]
    citation_check: CitationCheckOut
    generated_from: dict[str, int]  # counts of stored records used (papers, hypotheses, experiments, runs, notes)
    created_by: uuid.UUID
    created_at: datetime


class ReportListItem(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    status: ReportStatus
    created_at: datetime
