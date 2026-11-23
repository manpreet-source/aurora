"""Deterministic local hashing embedding (NOT a neural model; labelled `local-hash-v1` in every API response).

Word unigrams + padded character 3-grams are hashed (blake2b) into a fixed signed vector and L2-normalised. It captures
lexical/sub-word overlap (typos, inflections), not meaning. Real embeddings arrive with a pgvector-backed provider later:
`embed()` is the single seam, and the stored vector is tagged with the model name so stale rows can be re-embedded.
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

from ..contracts.memory import EMBEDDING_MODEL

DIM = 256
_WORD = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if len(t) >= 2]


def _features(text: str) -> list[tuple[str, float]]:
    feats: list[tuple[str, float]] = []
    for w in tokenize(text):
        feats.append(("w:" + w, 1.0))
        p = f"^{w}$"
        feats.extend(("c:" + p[i:i + 3], 0.5) for i in range(len(p) - 2))
    return feats


def embed(text: str) -> np.ndarray:
    vec = np.zeros(DIM, dtype=np.float32)
    for feat, weight in _features(text):
        h = int.from_bytes(hashlib.blake2b(feat.encode(), digest_size=8).digest(), "big")
        vec[h % DIM] += weight if (h >> 63) & 1 else -weight
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


def to_list(vec: np.ndarray) -> list[float]:
    return [round(float(x), 5) for x in vec]


def cosine_scores(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Cosine of unit vectors (rows of `matrix`) vs `query`; clipped to [0, 1] (negative similarity = unrelated)."""
    if matrix.size == 0:
        return np.zeros(0, dtype=np.float32)
    return np.clip(matrix @ query, 0.0, 1.0)


__all__ = ["DIM", "EMBEDDING_MODEL", "tokenize", "embed", "to_list", "cosine_scores"]
