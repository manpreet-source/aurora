"""Minimal Hugging Face Hub metadata client (read-only; token optional, never returned). Live use is UNVERIFIED."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from ..contracts.common import Availability
from ..contracts.hf_integration import HFModelOut
from ..errors import NotFound, Unavailable

# Tests install an httpx.MockTransport here; None = real network.
_transport: httpx.BaseTransport | None = None
_live_verified = False
_last_error = ""


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _transport, _live_verified, _last_error
    _transport, _live_verified, _last_error = t, False, ""


def live_state() -> tuple[bool, str]:
    return _live_verified, _last_error


def availability() -> Availability:
    return Availability.unverified  # never "available" until a human verifies against the real Hub


NONCOMMERCIAL_MARKERS = ("-nc", "nc-", "non-commercial", "noncommercial", "research", "cc-by-nc")
CUSTOM_LICENCES = ("other", "llama2", "llama3", "llama3.1", "llama3.2", "gemma", "openrail", "bigscience-openrail-m",
                   "creativeml-openrail-m")


def licence_warnings(license_: str | None, gated: bool) -> list[str]:
    w: list[str] = []
    if not license_:
        w.append("licence missing: no licence declared; do not assume reuse is permitted")
    else:
        low = license_.lower()
        if any(m in low for m in NONCOMMERCIAL_MARKERS):
            w.append(f"non-commercial or research-only licence ({license_}); commercial use may be prohibited")
        if low in CUSTOM_LICENCES:
            w.append(f"custom or restricted licence ({license_}); review the terms before any use")
        if low == "unknown":
            w.append("licence unknown")
    if gated:
        w.append("gated repository: access requires accepting terms on the Hub")
    return w


def _license(raw: dict[str, Any]) -> str | None:
    card = raw.get("cardData")
    if isinstance(card, dict) and card.get("license"):
        lic = card["license"]
        return str(lic[0] if isinstance(lic, list) and lic else lic)
    for t in raw.get("tags") or []:
        if isinstance(t, str) and t.startswith("license:"):
            return t[8:]
    return None


def _size(raw: dict[str, Any]) -> int | None:
    if isinstance(raw.get("usedStorage"), int):
        return int(raw["usedStorage"])
    sizes: list[Any] = [s.get("size") for s in raw.get("siblings") or [] if isinstance(s, dict)]
    if sizes and all(isinstance(x, int) for x in sizes):
        return sum(sizes)
    return None


def _dt(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None


def parse_model(raw: dict[str, Any], hub_url: str) -> HFModelOut:
    rid = str(raw.get("id") or raw.get("modelId") or "")
    gated = bool(raw.get("gated"))
    lic = _license(raw)
    return HFModelOut(
        repo_id=rid, pipeline_tag=raw.get("pipeline_tag"), license=lic, size_bytes=_size(raw),
        downloads=raw.get("downloads") if isinstance(raw.get("downloads"), int) else None,
        likes=raw.get("likes") if isinstance(raw.get("likes"), int) else None, gated=gated,
        tags=[t for t in raw.get("tags") or [] if isinstance(t, str)][:50], last_modified=_dt(raw.get("lastModified")),
        licence_warnings=licence_warnings(lic, gated), source_url=f"{hub_url.rstrip('/')}/{rid}")


class HubClient:
    def __init__(self, hub_url: str, token: str | None = None, timeout: float = 10.0) -> None:
        self.hub_url, self._token, self.timeout = hub_url.rstrip("/"), token, timeout

    @property
    def host(self) -> str:
        return (urlsplit(self.hub_url).hostname or "").lower()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        global _live_verified, _last_error
        headers = {"Accept": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        start = time.perf_counter()
        try:
            with httpx.Client(transport=_transport, timeout=self.timeout, follow_redirects=False) as c:
                resp = c.get(self.hub_url + path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            _last_error = f"Hub unreachable ({type(exc).__name__})"
            raise Unavailable("Hugging Face Hub is unreachable", details={"reason": type(exc).__name__}) from exc
        if resp.status_code == 404:
            raise NotFound("Repository not found on the Hub")
        if resp.status_code in (401, 403):
            _last_error = f"Hub rejected the request (HTTP {resp.status_code})"
            raise Unavailable("Hub rejected the request (private/gated repo or invalid token)",
                              details={"upstream_status": resp.status_code})
        if resp.status_code >= 300:
            _last_error = f"Hub error (HTTP {resp.status_code})"
            raise Unavailable("Hub returned an error", details={"upstream_status": resp.status_code})
        try:
            data = resp.json()
        except ValueError as exc:
            raise Unavailable("Hub returned malformed JSON") from exc
        if _transport is None:
            _live_verified, _last_error = True, f"last live call ok ({(time.perf_counter() - start) * 1000:.0f} ms)"
        return data

    def search(self, q: str | None, pipeline_tag: str | None, limit: int) -> list[HFModelOut]:
        params: dict[str, Any] = {"limit": limit, "full": "true", "config": "true"}
        if q:
            params["search"] = q
        if pipeline_tag:
            params["pipeline_tag"] = pipeline_tag
        data = self._get("/api/models", params)
        if not isinstance(data, list):
            raise Unavailable("Hub returned an unexpected search shape")
        return [parse_model(r, self.hub_url) for r in data if isinstance(r, dict) and (r.get("id") or r.get("modelId"))][
            :limit]

    def raw_detail(self, repo_id: str, revision: str | None = None) -> dict[str, Any]:
        path = f"/api/models/{quote(repo_id, safe='/')}"
        if revision and revision != "main":
            path += f"/revision/{quote(revision, safe='')}"
        data = self._get(path, {"blobs": "true"})
        if not isinstance(data, dict):
            raise Unavailable("Hub returned an unexpected detail shape")
        return data

    def detail(self, repo_id: str) -> HFModelOut:
        return parse_model(self.raw_detail(repo_id), self.hub_url)
