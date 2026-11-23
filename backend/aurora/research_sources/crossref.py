"""Crossref REST adapter (JSON). Sends a contact email only if `research_contact_email` is configured."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import quote

from ..contracts.research_sources import SourceName, SourceRecord, SourceSearchResult, SourceStatus
from .base import BaseSource

API_URL = "https://api.crossref.org/works"
_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def _text(s: str | None) -> str:
    return _WS.sub(" ", _TAGS.sub(" ", s or "")).strip()


def _date(item: dict[str, Any]) -> date | None:
    for k in ("issued", "published-print", "published-online", "published"):
        parts = (item.get(k) or {}).get("date-parts") or [[]]
        p = parts[0] if parts else []
        if p and isinstance(p[0], int):
            try:
                return date(p[0], p[1] if len(p) > 1 else 1, p[2] if len(p) > 2 else 1)
            except ValueError:
                return date(p[0], 1, 1)
    return None


def normalize_doi(value: str) -> str:
    v = value.strip()
    for p in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if v.lower().startswith(p):
            v = v[len(p):]
    return v.lower()


def to_record(item: dict[str, Any], retrieved_at: Any, attribution: str) -> SourceRecord | None:
    doi = item.get("DOI")
    title = _text((item.get("title") or [""])[0])
    if not doi or not title:
        return None
    authors = []
    for a in item.get("author") or []:
        n = " ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name") or ""
        if n.strip():
            authors.append(n.strip())
    lic = None
    for L in item.get("license") or []:
        if L.get("URL"):
            lic = L["URL"]
            if L.get("content-version") == "vor":
                break
    cited = item.get("is-referenced-by-count")
    return SourceRecord(
        source=SourceName.crossref, external_id=normalize_doi(doi), title=title, authors=authors,
        abstract=_text(item.get("abstract")), published_date=_date(item), doi=normalize_doi(doi),
        url=item.get("URL") or f"https://doi.org/{doi}", venue=_text((item.get("container-title") or [""])[0]) or None,
        license=lic, attribution=attribution, cited_by_count=cited if isinstance(cited, int) else None,
        retrieved_at=retrieved_at)


class CrossrefSource(BaseSource):
    name = SourceName.crossref
    base_url = API_URL
    rate_per_second = 1.0  # conservative; Crossref publishes higher polite-pool limits
    attribution = ("Bibliographic metadata from the Crossref REST API (api.crossref.org). Individual fields such as "
                   "abstracts are supplied by publishers and may carry their own rights; 'license' is the one the "
                   "publisher declared, if any.")

    def _search(self, query: str, limit: int, year_from: int | None, year_to: int | None) -> SourceSearchResult:
        params: dict[str, Any] = {"query": _text(query), "rows": limit}
        flt = []
        if year_from:
            flt.append(f"from-pub-date:{year_from}")
        if year_to:
            flt.append(f"until-pub-date:{year_to}")
        if flt:
            params["filter"] = ",".join(flt)
        if self.contact_email:
            params["mailto"] = self.contact_email
        r = self.fetch(self.base_url, params)
        if r.status != SourceStatus.ok or r.response is None:
            return SourceSearchResult(status=r.status, detail=r.detail)
        msg = r.response.json()["message"]
        now = self.now()
        recs = [x for i in msg.get("items", []) if (x := to_record(i, now, self.attribution))]
        total = msg.get("total-results")
        return SourceSearchResult(records=recs, status=SourceStatus.ok, total_hint=total if isinstance(total, int) else None)

    def _get(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        doi = normalize_doi(external_id)
        if not re.match(r"^10\.\d{4,9}/\S+$", doi):
            return None, SourceStatus.error, "not a valid DOI"
        params = {"mailto": self.contact_email} if self.contact_email else None
        r = self.fetch(f"{self.base_url}/{quote(doi, safe='/')}", params)
        if r.response is not None and r.response.status_code == 404:
            return None, SourceStatus.ok, "not found"
        if r.status != SourceStatus.ok or r.response is None:
            return None, r.status, r.detail
        return to_record(r.response.json()["message"], self.now(), self.attribution), SourceStatus.ok, ""
