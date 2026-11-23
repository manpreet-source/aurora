"""Route dataclass shared by routes.py and routes_*.py (kept separate to avoid circular imports)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Route:
    module: str
    method: str
    path: str
    summary: str
    perm: str | None = None
    req: Any = None
    resp: Any = None
    status: int = 200
    query: str = ""
    idem: bool = False
    sse: bool = False
    public: bool = False
    ext: bool = False  # route added to an already-delivered module (e.g. core_auth MFA); tests skip it until implemented


R = Route
