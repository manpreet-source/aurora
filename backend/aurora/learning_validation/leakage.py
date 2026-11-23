"""Leakage detection and leakage-safe splitting (pure functions, no I/O).

Method (documented limits): items are normalised (casefold, punctuation removed, whitespace collapsed); exact
duplicates are found by SHA-256 of the normalised text; near-duplicates by Jaccard similarity of character 5-shingles,
with candidate pairs found through bottom-k sketches (k=16) and then verified on the full shingle sets. Paraphrases,
translations and semantic duplicates are NOT detected. Eval overlap is an id match against `eval_reference_ids`
(exact, or `<ref>:...` / `<ref>/...` prefix); content of benchmark items is not fetched here.
"""

from __future__ import annotations

import hashlib
import random
import re
from collections import defaultdict

from ..contracts.learning_validation import DatasetItem, LeakageFinding, LeakageReport, SplitOut

METHOD = ("normalised-hash exact + char-5-shingle Jaccard near-duplicate (bottom-16 sketch candidates, verified "
          "exactly); eval overlap by id match; paraphrases are not detected")
SHINGLE = 5
SKETCH_K = 16
SPLITS = ("train", "validation", "test")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")


def normalise(text: str) -> str:
    return _WS.sub(" ", _PUNCT.sub(" ", text.casefold())).strip()


def norm_hash(text: str) -> str:
    return hashlib.sha256(normalise(text).encode()).hexdigest()


def shingles(norm: str) -> frozenset[int]:
    if len(norm) <= SHINGLE:
        return frozenset({int.from_bytes(hashlib.blake2b(norm.encode(), digest_size=8).digest(), "big")})
    return frozenset(int.from_bytes(hashlib.blake2b(norm[i:i + SHINGLE].encode(), digest_size=8).digest(), "big")
                     for i in range(len(norm) - SHINGLE + 1))


def jaccard(a: frozenset[int], b: frozenset[int]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _near_pairs(items: list[DatasetItem], threshold: float) -> list[tuple[int, int, float]]:
    sets = [shingles(normalise(i.text)) for i in items]
    index: dict[int, list[int]] = defaultdict(list)
    seen: set[tuple[int, int]] = set()
    out: list[tuple[int, int, float]] = []
    for idx, s in enumerate(sets):
        sketch = sorted(s)[:SKETCH_K]
        cands: set[int] = set()
        for h in sketch:
            cands.update(index[h])
            index[h].append(idx)
        for j in cands:
            if (j, idx) in seen:
                continue
            seen.add((j, idx))
            sim = jaccard(sets[j], s)
            if sim >= threshold:
                out.append((j, idx, sim))
    return out


def check(items: list[DatasetItem], eval_reference_ids: list[str], near_dup_threshold: float = 0.9) -> LeakageReport:
    findings: list[LeakageFinding] = []
    counts = {s: 0 for s in SPLITS}
    for it in items:
        if it.split is None:
            findings.append(LeakageFinding(kind="missing_split", item_a=it.id, splits=[]))
        else:
            counts[it.split] += 1
    split_items = [it for it in items if it.split is not None]
    exact_pairs: set[tuple[str, str]] = set()
    by_hash: dict[str, list[DatasetItem]] = defaultdict(list)
    for it in split_items:
        by_hash[norm_hash(it.text)].append(it)
    for group in by_hash.values():
        first_of: dict[str, DatasetItem] = {}
        for it in group:
            for other_split, other in first_of.items():
                if other_split != it.split:
                    findings.append(LeakageFinding(kind="exact_duplicate", item_a=other.id, item_b=it.id,
                                                   splits=sorted({other_split, str(it.split)}), similarity=1.0))
                    exact_pairs.add((other.id, it.id))
            first_of.setdefault(str(it.split), it)
    for a, b, sim in _near_pairs(split_items, near_dup_threshold):
        ia, ib = split_items[a], split_items[b]
        if ia.split != ib.split and (ia.id, ib.id) not in exact_pairs and (ib.id, ia.id) not in exact_pairs \
                and norm_hash(ia.text) != norm_hash(ib.text):
            findings.append(LeakageFinding(kind="near_duplicate", item_a=ia.id, item_b=ib.id,
                                           splits=sorted({str(ia.split), str(ib.split)}), similarity=round(sim, 4)))
    refs = [r for r in eval_reference_ids if r]
    for it in items:
        if any(it.id == r or it.id.startswith(r + ":") or it.id.startswith(r + "/") for r in refs):
            findings.append(LeakageFinding(kind="eval_overlap", item_a=it.id, splits=[it.split] if it.split else []))
    return LeakageReport(ok=not findings, counts=counts, findings=findings, method=METHOD)


def _group_of(it: DatasetItem, group_key: str | None) -> str | None:
    if group_key == "label":
        return f"label:{it.label}" if it.label is not None else None
    if group_key == "id_prefix":
        m = re.split(r"[:/]", it.id, maxsplit=1)
        return f"prefix:{m[0]}" if len(m) == 2 else None
    return None


GROUP_KEYS = ("label", "id_prefix")


def split(items: list[DatasetItem], ratios: tuple[float, float, float], seed: int,
          group_key: str | None) -> SplitOut:
    """Seeded split. Exact and near duplicates (Jaccard >= 0.9) are always kept in one split (union-find); optional
    `group_key` ('label' or 'id_prefix') additionally keeps items sharing that attribute together."""
    n = len(items)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        parent[find(a)] = find(b)

    first_hash: dict[str, int] = {}
    for i, it in enumerate(items):
        h = norm_hash(it.text)
        if h in first_hash:
            union(first_hash[h], i)
        else:
            first_hash[h] = i
    for a, b, _ in _near_pairs(items, 0.9):
        union(a, b)
    first_group: dict[str, int] = {}
    for i, it in enumerate(items):
        g = _group_of(it, group_key)
        if g is not None:
            if g in first_group:
                union(first_group[g], i)
            else:
                first_group[g] = i
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    ordered = sorted(groups.values(), key=lambda g: (-len(g), min(g)))
    rng = random.Random(seed)  # noqa: S311 - seeded, non-cryptographic shuffle  # nosec B311 - non-cryptographic use (seeded sampling/jitter)
    rng.shuffle(ordered)
    ordered.sort(key=lambda g: -len(g))  # big groups first (stable w.r.t. the seeded shuffle), small ones fill gaps
    total = sum(ratios)
    targets = [n * r / total for r in ratios]
    filled = [0, 0, 0]
    out: dict[str, list[str]] = {s: [] for s in SPLITS}
    for grp in ordered:
        deficits = [(targets[k] - filled[k]) / targets[k] if targets[k] > 0 else float("-inf") for k in range(3)]
        k = max(range(3), key=lambda x: (deficits[x], -x))
        filled[k] += len(grp)
        out[SPLITS[k]].extend(items[i].id for i in sorted(grp))
    by_id = {it.id: it for it in items}
    assigned = [it.model_copy(update={"split": s}) for s in SPLITS for it in (by_id[i] for i in out[s])]
    report = check(assigned, [], 0.9)
    return SplitOut(train=out["train"], validation=out["validation"], test=out["test"], leakage=report, seed=seed)
