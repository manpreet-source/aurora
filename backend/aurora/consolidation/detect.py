"""Pure detection algorithms (no DB). Heuristics are documented, deterministic and deliberately conservative.

Contradiction rules (lexical, NOT semantic proof), applied to record pairs whose word overlap is high:
  negation  : same remaining words, one text has an odd number of negation words and the other an even number
  numeric   : same non-numeric words, different sets of numbers
  antonym   : same words except one side has x and the other y for a pair in ANTONYMS
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

NEGATIONS = frozenset({"not", "no", "never", "cannot", "none", "without", "neither", "nor"})
ANTONYMS: tuple[tuple[str, str], ...] = (
    ("true", "false"), ("enabled", "disabled"), ("enable", "disable"), ("allow", "deny"), ("allowed", "denied"),
    ("allowed", "forbidden"), ("increase", "decrease"), ("increases", "decreases"), ("always", "never"),
    ("above", "below"), ("before", "after"), ("open", "closed"), ("on", "off"), ("safe", "unsafe"),
    ("valid", "invalid"), ("supported", "unsupported"), ("required", "optional"), ("present", "absent"),
    ("yes", "no"), ("higher", "lower"), ("more", "less"), ("alive", "dead"), ("active", "inactive"))
_WORD = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")
_NUM = re.compile(r"^[0-9]+(?:[.,][0-9]+)*$")
MIN_CORE_TOKENS = 2
CONTRA_MIN_COSINE = 0.4


@dataclass(frozen=True)
class Cand:
    id: str
    content: str
    content_hash: str
    trust: float = 0.0


def tokens(text: str) -> list[str]:
    t = text.lower().replace("n't", " not").replace("cannot", "can not")
    return _WORD.findall(t)


_AUX = frozenset({"do", "does", "did", "a", "an", "the"})


def _stem(t: str) -> str:
    return t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t


def _split(text: str) -> tuple[list[str], set[str], int]:
    """(non-number words without negations, numbers, negation count)."""
    toks = tokens(text)
    neg = sum(1 for t in toks if t in NEGATIONS)
    nums = {t.replace(",", ".") for t in toks if _NUM.match(t)}
    words = [_stem(t) for t in toks if t not in NEGATIONS and t not in _AUX and not _NUM.match(t)]
    return words, nums, neg


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def contradiction_reason(a: str, b: str) -> str | None:
    wa, na, ga = _split(a)
    wb, nb, gb = _split(b)
    sa, sb = set(wa), set(wb)
    if len(sa) < MIN_CORE_TOKENS or len(sb) < MIN_CORE_TOKENS:
        return None
    if (ga % 2) != (gb % 2) and _jaccard(sa, sb) >= 0.7:
        return "negation: same statement with opposite polarity"
    if na and nb and na != nb and _jaccard(sa, sb) >= 0.6:
        return f"numeric mismatch: {sorted(na)} vs {sorted(nb)}"
    for x, y in ANTONYMS:
        for p, q in ((x, y), (y, x)):
            if p in sa and q in sb and p not in sb and q not in sa:
                rest_a, rest_b = sa - {p}, sb - {q}
                if len(rest_a & rest_b) >= MIN_CORE_TOKENS and _jaccard(rest_a, rest_b) >= 0.6:
                    return f"antonym: '{p}' vs '{q}'"
    return None


def excerpt(text: str, limit: int = 240) -> str:
    t = " ".join(text.split())
    return t if len(t) <= limit else t[: limit - 1] + "..."


def _unit(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return m / n


def _find(parent: list[int], i: int) -> int:
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def find_duplicates(items: Sequence[Cand], vectors: np.ndarray, threshold: float) -> list[tuple[list[str], float, str]]:
    """Groups of >=2 records: (ids, min linking similarity, 'hash-exact' | 'embedding-cosine').

    Pairs that trip a contradiction rule are never grouped (a negated statement is not a duplicate)."""
    n = len(items)
    if n < 2:
        return []
    parent = list(range(n))
    pairs: list[tuple[int, int, float, bool]] = []
    by_hash: dict[str, list[int]] = {}
    for i, c in enumerate(items):
        by_hash.setdefault(c.content_hash, []).append(i)
    for idxs in by_hash.values():
        for j in idxs[1:]:
            pairs.append((idxs[0], j, 1.0, True))
    if vectors.shape[0] == n:
        sim = _unit(vectors.astype(np.float64)) @ _unit(vectors.astype(np.float64)).T
        iu, ju = np.where(np.triu(sim >= threshold, k=1))
        for i, j in zip(iu.tolist(), ju.tolist(), strict=True):
            if items[i].content_hash != items[j].content_hash and not contradiction_reason(items[i].content, items[j].content):
                pairs.append((i, j, float(sim[i, j]), False))
    for i, j, _s, _e in pairs:
        ri, rj = _find(parent, i), _find(parent, j)
        parent[rj] = ri if ri != rj else parent[rj]
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(_find(parent, i), []).append(i)
    out: list[tuple[list[str], float, str]] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        ms = set(members)
        link_sims = [s for i, j, s, _ in pairs if i in ms and j in ms]
        exact = all(e for i, j, _, e in pairs if i in ms and j in ms)
        out.append((sorted(items[i].id for i in members), round(min(link_sims), 4),
                    "hash-exact" if exact else "embedding-cosine"))
    return sorted(out)


def find_contradictions(items: Sequence[Cand], vectors: np.ndarray) -> list[tuple[str, str, str]]:
    """(id_a, id_b, reason) with id_a < id_b. Candidate pairs need cosine >= CONTRA_MIN_COSINE (or no vectors)."""
    n = len(items)
    if n < 2:
        return []
    if vectors.shape[0] == n:
        v = _unit(vectors.astype(np.float64))
        iu, ju = np.where(np.triu(v @ v.T >= CONTRA_MIN_COSINE, k=1))
        cand = list(zip(iu.tolist(), ju.tolist(), strict=True))
    else:
        cand = [(i, j) for i in range(n) for j in range(i + 1, n)]
    out: list[tuple[str, str, str]] = []
    for i, j in cand:
        a, b = items[i], items[j]
        if a.content_hash == b.content_hash:
            continue
        reason = contradiction_reason(a.content, b.content)
        if reason:
            x, y = sorted((a.id, b.id))
            out.append((x, y, reason))
    return sorted(out)
