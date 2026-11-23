"""Embedding providers and rerankers. Providers never fabricate: they raise `Unavailable` when they cannot work."""

from __future__ import annotations

import hashlib
import importlib.util
import math
import re
from collections.abc import Sequence
from typing import Any

import httpx
import numpy as np

from ..contracts.common import Availability
from ..contracts.embeddings import EmbeddingKind
from ..errors import Unavailable, UpstreamError

LOCAL_HASH_NAME = "local-hash"
ST_NAME = "sentence-transformers"
LEXICAL_RERANKER = "lexical-cross-v1"
_WORD = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if len(t) >= 2]


class LocalHashProvider:
    """Deterministic hashed word + char-3-gram vectors. NOT neural: captures lexical overlap, not meaning."""

    name = LOCAL_HASH_NAME
    kind = EmbeddingKind.local_hash.value
    model = "local-hash-v1"
    version = "1"
    neural = False
    DIM = 256

    @property
    def dim(self) -> int:
        return self.DIM

    def availability(self) -> Availability:
        return Availability.available

    def detail(self) -> str:
        return "Deterministic hashed n-gram vectors (numpy). Lexical similarity only; not a neural embedding model."

    def _one(self, text: str) -> list[float]:
        vec = np.zeros(self.DIM, dtype=np.float64)
        for w in tokenize(text):
            feats = [("w:" + w, 1.0)]
            p = f"^{w}$"
            feats += [("c:" + p[i:i + 3], 0.5) for i in range(len(p) - 2)]
            for feat, weight in feats:
                h = int.from_bytes(hashlib.blake2b(feat.encode(), digest_size=8).digest(), "big")
                vec[h % self.DIM] += weight if (h >> 63) & 1 else -weight
        norm = float(np.linalg.norm(vec))
        return [float(x) for x in (vec / norm if norm > 0 else vec)]

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]


class SentenceTransformersProvider:
    """Optional local neural model. Reports `unavailable` unless sentence-transformers is importable (it is not by
    default); never downloads anything at listing time. Loading happens lazily on first embed."""

    name = ST_NAME
    kind = EmbeddingKind.sentence_transformers.value
    version = "1"
    neural = True

    def __init__(self, model: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        self.model = model
        self._model: Any = None
        self._dim: int | None = None

    @property
    def dim(self) -> int | None:
        return self._dim

    @staticmethod
    def installed() -> bool:
        return importlib.util.find_spec("sentence_transformers") is not None

    def availability(self) -> Availability:
        return Availability.unverified if self.installed() else Availability.unavailable

    def detail(self) -> str:
        return ("sentence-transformers installed; model is loaded on first use (may need a local cache/download)."
                if self.installed() else "Python package sentence-transformers is not installed.")

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not self.installed():
            raise Unavailable("sentence-transformers is not installed")
        try:
            if self._model is None:
                from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

                self._model = SentenceTransformer(self.model)
            out = self._model.encode(list(texts), normalize_embeddings=True)
        except Exception as exc:  # noqa: BLE001 - model load/download failures are an availability matter
            raise Unavailable(f"sentence-transformers model failed: {type(exc).__name__}") from exc
        vecs = [[float(x) for x in row] for row in out]
        self._dim = len(vecs[0]) if vecs else self._dim
        return vecs


class GatewayEmbeddingProvider:
    """OpenAI-compatible `POST {base_url}/embeddings` via a configured gateway provider (key stays in the vault)."""

    kind = EmbeddingKind.openai_compatible.value
    neural = True
    version = "1"

    def __init__(self, provider_name: str, base_url: str, api_key: str | None, model: str | None, *,
                 status: str = "", known_dim: int | None = None, has_vectors: bool = False,
                 timeout: float = 30.0) -> None:
        self.name = f"gateway:{provider_name}"
        self.model = model or ""
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._status = status
        self._dim = known_dim
        self._verified = has_vectors
        self._timeout = timeout

    @property
    def dim(self) -> int | None:
        return self._dim

    def availability(self) -> Availability:
        if not self.model:
            return Availability.not_configured
        if self._status == "down":
            return Availability.unavailable
        return Availability.available if self._verified else Availability.unverified

    def detail(self) -> str:
        if not self.model:
            return "Provider has no default_model; set one to an embedding model."
        return f"POST {self._base}/embeddings with model {self.model!r}; unverified until a call has succeeded."

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not self.model:
            raise Unavailable("Gateway provider has no embedding model (default_model) configured")
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        try:
            r = httpx.post(f"{self._base}/embeddings", json={"model": self.model, "input": list(texts)},
                           headers=headers, timeout=self._timeout)
        except httpx.HTTPError as exc:
            raise Unavailable(f"Embedding provider unreachable ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise UpstreamError(f"Embedding provider returned HTTP {r.status_code}")
        try:
            rows = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
            vecs = [[float(x) for x in d["embedding"]] for d in rows]
        except (ValueError, KeyError, TypeError) as exc:
            raise UpstreamError("Embedding provider returned an unexpected payload") from exc
        if len(vecs) != len(texts) or not vecs or len({len(v) for v in vecs}) != 1 \
                or not all(math.isfinite(x) for v in vecs for x in v):
            raise UpstreamError("Embedding provider returned wrong count, ragged or non-finite vectors")
        self._dim = len(vecs[0])
        return vecs


# ---- rerankers --------------------------------------------------------------------------------------------------
class LexicalCrossReranker:
    """Fallback reranker: BM25-style term score + bigram overlap + query coverage over the candidate set.
    A lexical heuristic, NOT a neural cross-encoder."""

    name = LEXICAL_RERANKER
    neural = False

    def rerank(self, query: str, candidates: Sequence[str]) -> list[float]:
        q = tokenize(query)
        docs = [tokenize(c) for c in candidates]
        if not q or not docs:
            return [0.0] * len(docs)
        n = len(docs)
        avg = max(sum(len(d) for d in docs) / n, 1.0)
        df = {t: sum(1 for d in docs if t in d) for t in set(q)}
        qbi = set(zip(q, q[1:], strict=False))
        out: list[float] = []
        for d in docs:
            if not d:
                out.append(0.0)
                continue
            bm = 0.0
            for t in set(q):
                tf = d.count(t)
                if tf:
                    idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                    bm += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(d) / avg))
            bi = len(qbi & set(zip(d, d[1:], strict=False))) / len(qbi) if qbi else 0.0
            cov = len(set(q) & set(d)) / len(set(q))
            out.append(round(bm + bi + cov, 6))
        return out


class CrossEncoderReranker:
    """Optional neural cross-encoder (sentence-transformers); `available()` False unless installed."""

    name = "st-cross-encoder"
    neural = True

    def __init__(self, model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.model = model
        self._m: Any = None

    @staticmethod
    def available() -> bool:
        return SentenceTransformersProvider.installed()

    def rerank(self, query: str, candidates: Sequence[str]) -> list[float]:
        if not self.available():
            raise Unavailable("sentence-transformers is not installed (cross-encoder reranker unavailable)")
        try:
            if self._m is None:
                from sentence_transformers import CrossEncoder  # type: ignore[import-not-found]

                self._m = CrossEncoder(self.model)
            return [float(s) for s in self._m.predict([(query, c) for c in candidates])]
        except Exception as exc:  # noqa: BLE001
            raise Unavailable(f"cross-encoder failed: {type(exc).__name__}") from exc


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    x, y = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    d = float(np.linalg.norm(x) * np.linalg.norm(y))
    return float(x @ y / d) if d > 0 else 0.0
