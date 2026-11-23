"""Thread-safe in-process sliding-window rate limiter (per process; not shared across workers)."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Hashable
from dataclasses import dataclass

from ..errors import RateLimited


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    remaining: int
    retry_after: float  # seconds; 0 when allowed


class RateLimiter:
    def __init__(self, limit: int, window_seconds: float, *, max_keys: int = 10_000,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("limit must be >= 1 and window > 0")
        self.limit, self.window, self.max_keys, self._clock = limit, window_seconds, max_keys, clock
        self._hits: dict[Hashable, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, q: deque[float], now: float) -> None:
        while q and q[0] <= now - self.window:
            q.popleft()

    def check(self, key: Hashable) -> RateDecision:
        """Record one hit if allowed. Denied hits are not recorded (no self-extending lockout)."""
        now = self._clock()
        with self._lock:
            q = self._hits.get(key)
            if q is None:
                if len(self._hits) >= self.max_keys:
                    self._evict(now)
                q = self._hits[key] = deque()
            self._prune(q, now)
            if len(q) >= self.limit:
                return RateDecision(False, 0, max(0.0, q[0] + self.window - now))
            q.append(now)
            return RateDecision(True, self.limit - len(q), 0.0)

    def _evict(self, now: float) -> None:
        for k in list(self._hits):
            q = self._hits[k]
            self._prune(q, now)
            if not q:
                del self._hits[k]
        while len(self._hits) >= self.max_keys:  # still full of live keys: drop the oldest-inserted
            self._hits.pop(next(iter(self._hits)))

    def enforce(self, key: Hashable) -> RateDecision:
        d = self.check(key)
        if not d.allowed:
            secs = max(1, int(d.retry_after + 0.999))
            raise RateLimited("Rate limit exceeded", details={"retry_after": secs},
                              headers={"Retry-After": str(secs)})
        return d

    def reset(self, key: Hashable | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)
