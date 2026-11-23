"""Shared machinery for research-source adapters: egress guard, rate limit, TTL cache, status mapping.

Honesty: a failure is returned as a `SourceStatus`, never as data. Nothing here invents records.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..clock import utcnow
from ..contracts.common import Availability
from ..contracts.research_sources import (
    SourceHealth,
    SourceName,
    SourceRecord,
    SourceSearchResult,
    SourceStatus,
)

try:  # defusedxml is the required parser; fall back to a hardened stdlib parse when it is not installed
    from defusedxml import ElementTree as _safe_et  # type: ignore[import-untyped]

    DEFUSED = True
except ImportError:  # pragma: no cover - depends on the environment
    from xml.etree import ElementTree as _safe_et  # noqa: S405  # nosec B405 - fallback only when defusedxml is absent; parse_xml rejects DTD/entities first

    DEFUSED = False

DEFAULT_ALLOWLIST = ("export.arxiv.org", "api.crossref.org", "api.openalex.org", "eutils.ncbi.nlm.nih.gov")
USER_AGENT = "AuroraResearch/0.1 (research-source adapter)"
MAX_BODY_BYTES = 5_000_000
TOTAL_DEADLINE_S = 30.0  # wall-clock budget for one request (the httpx timeout is per operation only)
MAX_COOLDOWN_S = 3600.0
DEFAULT_COOLDOWN_S = 10.0  # 429 without a usable Retry-After
RETRIES = 2  # extra attempts for idempotent GETs on transport errors / 502-504
RETRY_STATUS = {502, 503, 504}


def parse_xml(data: bytes) -> Any:
    """Parse untrusted XML. DTDs/entities are rejected (defusedxml; or an explicit guard when it is missing)."""
    if not DEFUSED and (b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper()):
        raise ValueError("DTD/entity declarations are not accepted")
    return _safe_et.fromstring(data)  # noqa: S314  # nosec B314 - defusedxml, or DTD/entities rejected above


class RateLimiter:
    """Minimum spacing between requests. `reserve()` returns seconds to wait (0 = go now); the caller decides."""

    def __init__(self, per_second: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_second = per_second
        self.interval = 1.0 / per_second
        self._clock = clock
        self._next = 0.0
        self._lock = threading.Lock()

    def reserve(self, max_wait: float) -> float | None:
        """Reserve a slot. None = would wait longer than `max_wait` (nothing reserved)."""
        with self._lock:
            now = self._clock()
            wait = max(0.0, self._next - now)
            if wait > max_wait:
                return None
            self._next = max(now, self._next) + self.interval
            return wait


class TTLCache:
    def __init__(self, ttl: float, clock: Callable[[], float] = time.monotonic, max_entries: int = 512) -> None:
        self.ttl, self._clock, self.max = ttl, clock, max_entries
        self._d: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        with self._lock:
            item = self._d.get(key)
            if item is None:
                return None
            if self._clock() - item[0] > self.ttl:
                del self._d[key]
                return None
            return item[1]

    def put(self, key: Any, value: Any) -> None:
        if self.ttl <= 0:
            return
        with self._lock:
            if len(self._d) >= self.max:
                self._d.pop(min(self._d, key=lambda k: self._d[k][0]))
            self._d[key] = (self._clock(), value)

    def __len__(self) -> int:
        with self._lock:
            return len(self._d)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


class _TooLarge(Exception):
    pass


class _Deadline(Exception):
    pass


class FetchResult:
    __slots__ = ("detail", "response", "retry_after", "status")

    def __init__(self, status: SourceStatus, response: httpx.Response | None = None, detail: str = "",
                 retry_after: float | None = None) -> None:
        self.status, self.response, self.detail, self.retry_after = status, response, detail, retry_after


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None


class BaseSource:
    """Common adapter behaviour. Subclasses implement `_search` and `_get` using `self.fetch(...)`."""

    name: SourceName
    base_url: str
    rate_per_second: float = 1.0
    max_wait_seconds: float = 5.0
    attribution: str = ""

    def __init__(self, *, transport: httpx.BaseTransport | None = None, allowlist: list[str] | tuple[str, ...] | None = None,
                 cache_ttl: float = 3600.0, contact_email: str | None = None, timeout: float = 15.0,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 enabled: bool = True) -> None:
        self._transport = transport
        self.allowlist = {h.lower() for h in (allowlist if allowlist is not None else DEFAULT_ALLOWLIST)}
        self.contact_email = contact_email
        self.timeout = timeout
        self._sleep = sleep
        self.enabled = enabled
        self._clock = clock
        self.blocked_until = 0.0  # remote 429 cooldown (clock units); fetch short-circuits until it passes
        self.limiter = RateLimiter(self.rate_per_second, clock)
        self.cache = TTLCache(cache_ttl, clock)
        self.live_verified = False  # only ever set by an explicit live smoke test (`mark_live_verified`)
        self.last_status: SourceStatus | None = None
        self.last_detail = ""

    # ---- honesty -------------------------------------------------------------------------------------------------
    def mark_live_verified(self) -> None:
        """Called ONLY by the AURORA_LIVE_TESTS smoke test after a real successful network round trip."""
        self.live_verified = True

    def health(self) -> SourceHealth:
        if not self.enabled:
            avail, detail = Availability.not_configured, "disabled by configuration"
        elif self.live_verified:
            avail, detail = Availability.available, "live smoke test passed in this process"
        elif self.last_status in (SourceStatus.offline, SourceStatus.blocked):
            avail, detail = Availability.unavailable, f"last request: {self.last_status.value}. {self.last_detail}".strip()
        else:
            avail, detail = Availability.unverified, "implemented; never verified against the live service here"
        return SourceHealth(source=self.name, availability=avail, live_verified=self.live_verified,
                            rate_limit_per_second=self.rate_per_second, cache_entries=len(self.cache), detail=detail)

    # ---- HTTP ------------------------------------------------------------------------------------------------------
    def _headers(self) -> dict[str, str]:
        ua = USER_AGENT + (f" mailto:{self.contact_email}" if self.contact_email else "")
        return {"User-Agent": ua, "Accept": "*/*"}

    def _egress_ok(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.scheme != "https":
            return "only https is allowed"
        if (parts.hostname or "").lower() not in self.allowlist:
            return f"host {parts.hostname!r} is not on the research egress allowlist"
        return None

    def fetch(self, url: str, params: dict[str, Any] | None = None) -> FetchResult:
        if not self.enabled:
            return self._note(FetchResult(SourceStatus.disabled, detail="source disabled"))
        reason = self._egress_ok(url)
        if reason:
            return self._note(FetchResult(SourceStatus.blocked, detail=reason))
        remaining = self.blocked_until - self._clock()
        if remaining > 0:
            return self._note(FetchResult(SourceStatus.rate_limited, detail="remote rate limit cooldown (no request sent)",
                                          retry_after=remaining))
        resp: httpx.Response | None = None
        detail = ""
        for attempt in range(RETRIES + 1):
            if attempt:
                self._sleep(min(4.0, 0.5 * 2 ** (attempt - 1)) * (0.5 + random.random()))  # noqa: S311 - jitter  # nosec B311 - non-cryptographic use (seeded sampling/jitter)
            wait = self.limiter.reserve(self.max_wait_seconds)
            if wait is None:
                return self._note(FetchResult(SourceStatus.rate_limited, detail="local rate limit",
                                              retry_after=self.limiter.interval))
            if wait > 0:
                self._sleep(wait)
            try:
                resp = self._get_bounded(url, params)
            except _TooLarge:
                return self._note(FetchResult(SourceStatus.error, None, "response too large"))
            except (httpx.TimeoutException, httpx.TransportError, _Deadline) as exc:
                resp, detail = None, f"{type(exc).__name__}"
                continue
            if resp.status_code in RETRY_STATUS and attempt < RETRIES:
                continue
            break
        if resp is None:
            return self._note(FetchResult(SourceStatus.offline, detail=detail))
        if resp.status_code == 429:
            ra = _retry_after(resp)
            cool = min(MAX_COOLDOWN_S, ra if ra is not None and ra > 0 else DEFAULT_COOLDOWN_S)
            self.blocked_until = self._clock() + cool
            return self._note(FetchResult(SourceStatus.rate_limited, resp, "remote rate limit (HTTP 429)", cool))
        if 300 <= resp.status_code < 400:
            return self._note(FetchResult(SourceStatus.blocked, resp, "redirect refused (no redirects are followed)"))
        if resp.status_code >= 400:
            return self._note(FetchResult(SourceStatus.error, resp, f"HTTP {resp.status_code}"))
        return self._note(FetchResult(SourceStatus.ok, resp))

    def _get_bounded(self, url: str, params: dict[str, Any] | None) -> httpx.Response:
        """GET that aborts as soon as MAX_BODY_BYTES or the total deadline is exceeded (never buffers an unbounded body)."""
        deadline = time.monotonic() + TOTAL_DEADLINE_S
        with httpx.Client(transport=self._transport, timeout=self.timeout, follow_redirects=False,
                          headers=self._headers()) as c, c.stream("GET", url, params=params) as r:
            declared = r.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
                raise _TooLarge
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf.extend(chunk)
                if len(buf) > MAX_BODY_BYTES:
                    raise _TooLarge
                if time.monotonic() > deadline:
                    raise _Deadline("total deadline exceeded")
            headers = [(k, v) for k, v in r.headers.multi_items()
                       if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
            return httpx.Response(r.status_code, headers=headers, content=bytes(buf), request=r.request)

    def retry_after_seconds(self) -> float:
        """Seconds a client should wait before retrying a rate-limited source (remote cooldown, else local interval)."""
        return max(self.blocked_until - self._clock(), self.limiter.interval)

    def _note(self, r: FetchResult) -> FetchResult:
        self.last_status, self.last_detail = r.status, r.detail
        return r

    # ---- ResearchSource protocol ------------------------------------------------------------------------------------
    def search(self, query: str, *, limit: int = 10, year_from: int | None = None,
               year_to: int | None = None) -> SourceSearchResult:
        key = ("s", query.strip().lower(), limit, year_from, year_to)
        hit = self.cache.get(key)
        if hit is not None:
            return SourceSearchResult(records=list(hit[0]), status=SourceStatus.cached, detail="served from cache",
                                      total_hint=hit[1])
        try:
            res = self._search(query, limit, year_from, year_to)
        except Exception as exc:  # parse failures etc.: a status, never data
            return SourceSearchResult(status=SourceStatus.error, detail=f"unparsable response: {type(exc).__name__}")
        if res.status == SourceStatus.ok:
            self.cache.put(key, (tuple(res.records), res.total_hint))
        return res

    def get(self, external_id: str) -> SourceRecord | None:
        return self.get_with_status(external_id)[0]

    def get_with_status(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        """(record|None, status, detail). record None with status ok/cached means 'not found'."""
        key = ("g", external_id.strip().lower())
        hit = self.cache.get(key)
        if hit is not None:
            return hit, SourceStatus.cached, "served from cache"
        try:
            rec, status, detail = self._get(external_id.strip())
        except Exception as exc:
            return None, SourceStatus.error, f"unparsable response: {type(exc).__name__}"
        if rec is not None and status == SourceStatus.ok:
            self.cache.put(key, rec)
        return rec, status, detail

    def _search(self, query: str, limit: int, year_from: int | None, year_to: int | None) -> SourceSearchResult:
        raise NotImplementedError

    def _get(self, external_id: str) -> tuple[SourceRecord | None, SourceStatus, str]:
        raise NotImplementedError

    @staticmethod
    def now() -> Any:
        return utcnow()
