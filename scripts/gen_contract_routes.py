"""Regenerate the route tables in docs/CONTRACT.md (between the ROUTES markers) from
backend/aurora/contracts/routes.py. Run: .venv/bin/python scripts/gen_contract_routes.py [--check]"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from aurora.contracts.permissions import EXT_PERMISSIONS  # noqa: E402
from aurora.contracts.policies import EXT_BUILTIN_POLICIES  # noqa: E402
from aurora.contracts.routes import ROUTES  # noqa: E402
from aurora.modules import MODULES  # noqa: E402

BEGIN, END = "<!-- ROUTES:BEGIN -->", "<!-- ROUTES:END -->"
MBEGIN, MEND = "<!-- MODULES:BEGIN -->", "<!-- MODULES:END -->"
PBEGIN, PEND = "<!-- POLICIES:BEGIN -->", "<!-- POLICIES:END -->"


def fmt(t: object) -> str:
    if t is None:
        return "-"
    s = getattr(t, "__name__", None) if not getattr(t, "__args__", None) or hasattr(t, "model_fields") else None
    s = s or str(t)
    return re.sub(r"(\w+\.)+", "", s).replace("typing.", "")


def render() -> str:
    out = []
    for m in MODULES:
        rs = [r for r in ROUTES if r.module == m.name]
        if not rs:
            continue
        out += [f"#### {m.name}", "", "| Method | Path | Auth | Request | Response | Notes |", "|---|---|---|---|---|---|"]
        for r in rs:
            auth = "public" if r.public else (f"`{r.perm}`" if r.perm else "any user")
            notes = [r.summary]
            if r.query:
                notes.append(f"query: `{r.query}`")
            if r.idem:
                notes.append("Idempotency-Key")
            if r.sse:
                notes.append("**SSE**")
            resp = "SSE stream" if r.sse else (fmt(r.resp) if r.resp else ("empty" if r.status == 204 else "-"))
            out.append(f"| {r.method} | `/api/v1{r.path}` | {auth} | {fmt(r.req)} | {resp} ({r.status}) | {'; '.join(notes)} |")
        out.append("")
    return "\n".join(out)


def render_modules() -> str:
    out = ["| # | Module | Phase | Ceiling maturity | Routes | Purpose |", "|---|---|---|---|---|---|"]
    for i, m in enumerate(MODULES, 1):
        n = sum(1 for r in ROUTES if r.module == m.name)
        out.append(f"| {i} | `{m.name}` | {m.phase} | {m.maturity} | {n} | {m.description} |")
    return "\n".join(out) + "\n"


def render_policies() -> str:
    out = ["| Name | Action pattern | Risk | Decision | Locked |", "|---|---|---|---|---|"]
    for name, pat, risk, dec, locked, _desc in EXT_BUILTIN_POLICIES:
        out.append(f"| {name} | `{pat}` | {risk.value} | {dec.value} | {'yes' if locked else 'no'} |")
    out += ["", f"Phase 2-9 permissions added to the catalogue: {len(EXT_PERMISSIONS)} (see `contracts/permissions.py`)."]
    return "\n".join(out) + "\n"


def _sub(text: str, begin: str, end: str, body: str) -> str:
    return re.sub(re.escape(begin) + r".*?" + re.escape(end), lambda _: f"{begin}\n\n{body}\n{end}", text, flags=re.S)


def main() -> int:
    doc = ROOT / "docs" / "CONTRACT.md"
    text = doc.read_text()
    new = _sub(text, BEGIN, END, render())
    new = _sub(new, MBEGIN, MEND, render_modules()) if MBEGIN in new else new
    new = _sub(new, PBEGIN, PEND, render_policies()) if PBEGIN in new else new
    if "--check" in sys.argv:
        return 0 if new == text else 1
    doc.write_text(new)
    print(f"updated {doc} ({len(ROUTES)} routes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
