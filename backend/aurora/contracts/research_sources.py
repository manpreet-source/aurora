"""research_sources contract: external scholarly-source adapters (arXiv, Crossref, OpenAlex, PubMed).

Honesty: every record carries source, licence/attribution and retrieval time. Adapters NEVER fabricate: when offline,
rate-limited or erroring they return an explicit status, not data. Live access is `unverified` unless a live smoke test
(AURORA_LIVE_TESTS=1) was run; offline tests use recorded fixtures / httpx.MockTransport.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import Field

from .common import Availability, RequestSchema, Schema


class SourceName(StrEnum):
    arxiv = "arxiv"
    crossref = "crossref"
    openalex = "openalex"
    pubmed = "pubmed"


class SourceStatus(StrEnum):
    ok = "ok"
    cached = "cached"
    offline = "offline"  # network unreachable / DNS / timeout
    rate_limited = "rate_limited"
    blocked = "blocked"  # egress policy / SSRF guard / not approved
    error = "error"  # HTTP error or unparsable response
    disabled = "disabled"


class SourceRecord(Schema):
    """Normalised bibliographic record. `abstract` may be empty (many sources do not provide it)."""

    source: SourceName
    external_id: str  # arXiv id, DOI (crossref), OpenAlex id, PMID
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str = ""
    published_date: date | None = None
    doi: str | None = None
    url: str | None = None
    venue: str | None = None
    license: str | None = None  # as declared by the source; None = unknown (never guessed)
    attribution: str = ""  # required attribution/terms line for display
    cited_by_count: int | None = None
    retrieved_at: datetime


class SourceError(Schema):
    source: SourceName
    status: SourceStatus
    detail: str = ""
    retry_after_seconds: float | None = None


class SourceHealth(Schema):
    source: SourceName
    availability: Availability  # unverified by default (no live calls in offline tests)
    live_verified: bool = False
    rate_limit_per_second: float
    cache_entries: int = 0
    detail: str = ""


class SourceSearchIn(RequestSchema):
    query: str = Field(min_length=1, max_length=500)
    sources: list[SourceName] = Field(default_factory=lambda: list(SourceName))
    limit: int = Field(default=10, ge=1, le=50)  # per source
    year_from: int | None = Field(default=None, ge=1800, le=2200)
    year_to: int | None = Field(default=None, ge=1800, le=2200)
    use_cache: bool = True


class SourceSearchOut(Schema):
    query: str
    results: list[SourceRecord]
    errors: list[SourceError]  # per-source failures; partial results are normal
    from_cache: list[SourceName] = Field(default_factory=list)


class SourceSearchResult(Schema):
    """What a single adapter's `search()` returns (see protocols.ResearchSource)."""

    records: list[SourceRecord] = Field(default_factory=list)
    status: SourceStatus = SourceStatus.ok
    detail: str = ""
    total_hint: int | None = None
