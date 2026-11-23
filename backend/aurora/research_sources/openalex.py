"""OpenAlex adapter (JSON). Metadata is CC0; abstracts are rebuilt from the inverted index the API returns."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import quote

from ..contracts.research_sources import SourceName, SourceRecord, SourceSearchResult, SourceStatus
from .base import BaseSource

API_URL = "https://api.openalex.org/works"
_ID = re.compile(r"^W\d+$", re.I)
_DOI = re.compile(r"^10\.\d{4,9}/\S+$")


def _short_id(value: str | None) -> str:
    return (value or "").rstrip("/").rsplit("/", 1)[-1]


def abstract_from_index(idx: dict[str, list[int]] | None) -> str:
    """Rebuild text from OpenAlex's inverted index (word -> positions)."""
    if not idx:
        return ""
    slots: dict[int, str] = {}
    for word, positions in idx.items():
        for p in positions:
            if isinstance(p, int):
                slots[p] = word
    return " ".join(slots[k] for k in sorted(slots))


def _doi(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip()
    for p in ("https://doi.org/", "http://doi.org/"):
        if v.lower().startswith(p):
            v = v[len(p):]
    return v.lower() or None


def _date(item: dict[str, Any]) -> date | None:
    s = item.get("publication_date")
    if isinstance(s, str):
        try:
            return date.fromisoformat(s)
        except ValueError:
            pass
    y = item.get("publication_year")
    return date(y, 1, 1) if isinstance(y, int) and 1 <= y <= 9999 else None


def to_record(item: dict[str, Any], retrieved_at: Any, attribution: str) -> SourceRecord | None:
    wid = _short_id(item.get("id"))
    title = (item.get("title") or item.get("display_name") or "").strip()
    if not wid or not title:
        return None
    authors = [n for a in item.get("authorships") or []
               if (n := ((a.get("author") or {}).get("display_name") or "").strip())]
    loc = item.get("primary_location") or {}
    src = loc.get("source") or {}
    cited = item.get("cited_by_count")
    doi = _doi(item.get("doi"))
    return SourceRecord(
        source=SourceName.openalex, external_id=wid, title=title, authors=authors,
        abstract=abstract_from_index(item.get("abstract_inverted_index")), published_date=_date(item), doi=doi,
        url=(f"https://doi.org/{doi}" if doi else loc.get("landing_page_url") or item.get("id")),
        venue=(src.get("display_name") or None), license=loc.get("license") or None, attribution=attribution,
        cited_by_count=cited if isinstance(cited, int) else None, retrieved_at=retrieved_at)


class OpenAlexSource(BaseSource):
    name = SourceName.openalex
    base_url = API_URL
    rate_per_second = 5.0  # well below the documented polite limit
    attribution = ("Bibliographic metadata from OpenAlex (openalex.org), released under CC0. 'license' is the "
                   "open-access licence of the primary location as reported by OpenAlex, if any.")

    def _search(self, query: str, limit: int, year_from: int | None, year_to: int | None) -> SourceSearchResult:
        params: dict[str, Any] = {"search": query.strip(), "per-page": limit}
        flt = []
        if year_from:
            flt.append(f"from_publication_date:{year_from}-01-01")
        if year_to:
            flt.append(f"to_publication_date:{year_to}-12-31")
        if flt:
            params["filter"] = ",".join(flt)
        if self.contact_email:
            params["mailto"] = self.contact_email
        r = self.fetch(self.base_url, params)
        if r.status != SourceStatus.ok or r.response is None:
            return SourceSearchResult(status=r.status, detail=r.detail)
        body = r.response.json()
        now = self.now()
        recs = [x for i in body.get("results", []) if (x := to_record(i, now, self.attribution))]
        total = (body.get("meta") or {}).get("count")
        return SourceSearchResult(records=recs, status=SourceStatus.ok, total_hint=total if isinstance(total, int) else None)

    def _get(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        ident = external_id.strip()
        if _ID.match(ident):
            path = ident.upper()
        elif _DOI.match(_doi(ident) or ""):
            path = "doi:" + quote(_doi(ident) or "", safe="/")
        else:
            return None, SourceStatus.error, "not a valid OpenAlex id (W...) or DOI"
        params = {"mailto": self.contact_email} if self.contact_email else None
        r = self.fetch(f"{self.base_url}/{path}", params)
        if r.response is not None and r.response.status_code == 404:
            return None, SourceStatus.ok, "not found"
        if r.status != SourceStatus.ok or r.response is None:
            return None, r.status, r.detail
        return to_record(r.response.json(), self.now(), self.attribution), SourceStatus.ok, ""


def build_source(**kw: Any) -> OpenAlexSource:
    return OpenAlexSource(**kw)
