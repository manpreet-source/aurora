"""PubMed adapter via NCBI E-utilities (esearch -> efetch XML, parsed with the hardened parser in base)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from xml.etree.ElementTree import Element  # noqa: S405 - type only; parsing goes through base.parse_xml  # nosec B405 - type annotation only; parsing goes through base.parse_xml

from ..contracts.research_sources import SourceName, SourceRecord, SourceSearchResult, SourceStatus
from .base import BaseSource, parse_xml

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_PMID = re.compile(r"^\d{1,9}$")
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _txt(el: Element | None) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def _pub_date(art: Element) -> date | None:
    d = art.find(".//Journal/JournalIssue/PubDate")
    if d is None:
        d = art.find(".//ArticleDate")
    if d is None:
        return None
    y = _txt(d.find("Year"))
    if not y.isdigit():
        m = re.match(r"(\d{4})", _txt(d.find("MedlineDate")))
        return date(int(m.group(1)), 1, 1) if m else None
    mo = _txt(d.find("Month")).lower()[:3]
    month = int(mo) if mo.isdigit() else _MONTHS.get(mo, 1)
    day = _txt(d.find("Day"))
    try:
        return date(int(y), month, int(day) if day.isdigit() else 1)
    except ValueError:
        return date(int(y), 1, 1)


def to_record(pa: Element, retrieved_at: Any, attribution: str) -> SourceRecord | None:
    pmid = _txt(pa.find("MedlineCitation/PMID"))
    art = pa.find("MedlineCitation/Article")
    if art is None or not pmid:
        return None
    title = _txt(art.find("ArticleTitle"))
    if not title:
        return None
    authors = []
    for a in art.findall("AuthorList/Author"):
        n = " ".join(x for x in (_txt(a.find("ForeName")), _txt(a.find("LastName"))) if x) or _txt(a.find("CollectiveName"))
        if n:
            authors.append(n)
    abstract = " ".join(t for t in (_txt(x) for x in art.findall("Abstract/AbstractText")) if t)
    doi = None
    for i in pa.findall("PubmedData/ArticleIdList/ArticleId"):
        if i.get("IdType") == "doi":
            doi = _txt(i).lower() or None
    return SourceRecord(
        source=SourceName.pubmed, external_id=pmid, title=title, authors=authors, abstract=abstract,
        published_date=_pub_date(art), doi=doi, url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        venue=_txt(art.find("Journal/Title")) or None, license=None,  # PubMed does not declare a per-article licence
        attribution=attribution, cited_by_count=None, retrieved_at=retrieved_at)


class PubMedSource(BaseSource):
    name = SourceName.pubmed
    base_url = EUTILS
    rate_per_second = 3.0  # NCBI limit without an API key
    attribution = ("Citation data from PubMed (NCBI/NLM, pubmed.ncbi.nlm.nih.gov). Abstracts may be copyrighted by "
                   "their publishers; no per-article licence is declared by PubMed, so 'license' is unknown.")

    def _common(self) -> dict[str, Any]:
        p: dict[str, Any] = {"tool": "aurora"}
        if self.contact_email:
            p["email"] = self.contact_email
        return p

    def _efetch(self, pmids: list[str]) -> tuple[list[SourceRecord], SourceStatus, str]:
        r = self.fetch(f"{self.base_url}/efetch.fcgi",
                       {"db": "pubmed", "id": ",".join(pmids), "retmode": "xml", **self._common()})
        if r.status != SourceStatus.ok or r.response is None:
            return [], r.status, r.detail
        root = parse_xml(r.response.content)
        now = self.now()
        recs = [x for pa in root.findall("PubmedArticle") if (x := to_record(pa, now, self.attribution))]
        by_id = {x.external_id: x for x in recs}
        return [by_id[i] for i in pmids if i in by_id], SourceStatus.ok, ""  # keep relevance order

    def _search(self, query: str, limit: int, year_from: int | None, year_to: int | None) -> SourceSearchResult:
        params: dict[str, Any] = {"db": "pubmed", "term": query.strip(), "retmax": limit, "retmode": "json",
                                  **self._common()}
        if year_from or year_to:
            params.update(datetype="pdat", mindate=str(year_from or 1800), maxdate=str(year_to or 2200))
        r = self.fetch(f"{self.base_url}/esearch.fcgi", params)
        if r.status != SourceStatus.ok or r.response is None:
            return SourceSearchResult(status=r.status, detail=r.detail)
        res = r.response.json()["esearchresult"]
        ids = [i for i in res.get("idlist", []) if _PMID.match(str(i))]
        count = res.get("count")
        total = int(count) if isinstance(count, str) and count.isdigit() else None
        if not ids:
            return SourceSearchResult(status=SourceStatus.ok, total_hint=total)
        recs, status, detail = self._efetch([str(i) for i in ids])
        if status != SourceStatus.ok:
            return SourceSearchResult(status=status, detail=detail)
        return SourceSearchResult(records=recs, status=SourceStatus.ok, total_hint=total)

    def _get(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        pmid = external_id.strip().removeprefix("PMID:").strip()
        if not _PMID.match(pmid):
            return None, SourceStatus.error, "not a valid PMID"
        recs, status, detail = self._efetch([pmid])
        if status != SourceStatus.ok:
            return None, status, detail
        return (recs[0] if recs else None), SourceStatus.ok, "" if recs else "not found"


def build_source(**kw: Any) -> PubMedSource:
    return PubMedSource(**kw)
