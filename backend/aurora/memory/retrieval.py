"""Hybrid ranking: BM25-style keyword score + cosine over local hash embeddings, min-max fused (default 0.5/0.5).

Pure functions (no DB) so they are unit-testable and replaceable by a pgvector query later.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

import numpy as np

from .embedding import cosine_scores, embed, tokenize

K1, B = 1.5, 0.75
MIN_COSINE = 0.12  # hashed n-gram cosine below this is collision noise, not similarity


@dataclass(frozen=True)
class Scored:
    index: int
    score: float
    keyword: float  # min-max normalised within this candidate set (0..1)
    semantic: float  # min-max normalised within this candidate set (0..1)


def bm25_scores(query: str, docs: list[str]) -> np.ndarray:
    q_terms = set(tokenize(query))
    toks = [tokenize(d) for d in docs]
    n = len(docs)
    out = np.zeros(n, dtype=np.float64)
    if not q_terms or n == 0:
        return out
    avgdl = (sum(len(t) for t in toks) / n) or 1.0
    df = {t: sum(1 for d in toks if t in set(d)) for t in q_terms}
    for i, d in enumerate(toks):
        tf = Counter(d)
        dl = len(d)
        s = 0.0
        for t in q_terms:
            f = tf.get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / avgdl))
        out[i] = s
    return out


def _minmax(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    hi, lo = float(x.max()), float(x.min())
    if hi <= 0:
        return np.zeros_like(x)
    if hi == lo:
        return (x > 0).astype(np.float64)
    return (x - lo) / (hi - lo)


def rank(query: str, docs: list[str], vectors: np.ndarray, *, mode: str = "hybrid", k: int = 8,
         w_keyword: float = 0.5, w_semantic: float = 0.5) -> list[Scored]:
    """Rank candidates; returns up to k with a non-zero relevance signal, best first (ties: lower index first)."""
    n = len(docs)
    if n == 0:
        return []
    kw_raw = bm25_scores(query, docs) if mode in ("hybrid", "keyword") else np.zeros(n)
    if mode in ("hybrid", "semantic"):
        sem_raw = cosine_scores(embed(query), vectors).astype(np.float64)
        sem_raw = np.where(sem_raw >= MIN_COSINE, sem_raw, 0.0)
    else:
        sem_raw = np.zeros(n)
    kw, sem = _minmax(kw_raw), _minmax(sem_raw)
    if mode == "keyword":
        fused = kw
    elif mode == "semantic":
        fused = sem
    else:
        fused = (w_keyword * kw + w_semantic * sem) / (w_keyword + w_semantic)
    order = sorted((i for i in range(n) if fused[i] > 0), key=lambda i: (-fused[i], i))[:k]
    return [Scored(i, float(fused[i]), float(kw[i]), float(sem[i])) for i in order]
