"""Tolerant parsers for the line-oriented formats the agents ask the model for. Unparseable output yields nothing
(never fabricated structure)."""

from __future__ import annotations

import re
from typing import Any

_KV = re.compile(r"(\w+)\s*=\s*([0-9]+(?:\.[0-9]+)?)")


def tagged_lines(text: str, tag: str) -> list[str]:
    pat = re.compile(rf"^\s*(?:[-*\d.)\s]*)\**{re.escape(tag)}\**\s*:\s*(.+?)\s*$", re.IGNORECASE)
    return [m.group(1) for ln in text.splitlines() if (m := pat.match(ln))]


def pipe_fields(line: str) -> tuple[str, dict[str, float], list[str]]:
    """'title | novelty=4 | feasibility=3 | free text' -> (title, {novelty:4,...}, [free text parts])."""
    parts = [p.strip() for p in line.split("|")]
    nums: dict[str, float] = {}
    free: list[str] = []
    for p in parts[1:]:
        kv = _KV.fullmatch(p)
        if kv:
            nums[kv.group(1).lower()] = float(kv.group(2))
        elif p:
            free.append(p)
    return parts[0], nums, free


_STEP = re.compile(r"^\s*(\d+)[.)]\s*\[([a-z_]+)\]\s*(.+?)\s*(?:\|\s*after\s*:\s*(.*))?$", re.IGNORECASE)


def plan_steps(text: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for ln in text.splitlines():
        m = _STEP.match(ln)
        if not m:
            continue
        after_raw = (m.group(4) or "").strip().lower()
        deps = [int(x) for x in re.findall(r"\d+", after_raw)] if after_raw and after_raw != "none" else []
        steps.append({"id": int(m.group(1)), "owner": m.group(2).lower(), "title": m.group(3).strip(),
                      "depends_on": deps})
    return steps


def extract_code(text: str) -> str | None:
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip("\n") if m else None
