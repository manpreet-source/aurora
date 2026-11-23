from __future__ import annotations

import numpy as np
from aurora.consolidation import detect
from aurora.memory.embedding import embed


def cands(*texts: str) -> tuple[list[detect.Cand], np.ndarray]:
    items = [detect.Cand(id=f"{i:02d}", content=t, content_hash=f"h-{t.lower().strip()}") for i, t in enumerate(texts)]
    return items, np.stack([embed(t) for t in texts])


def test_negation_rule() -> None:
    assert detect.contradiction_reason("The service is enabled by default", "The service is not enabled by default")
    assert detect.contradiction_reason("It doesn't support streaming", "It supports streaming")


def test_numeric_rule() -> None:
    r = detect.contradiction_reason("The rate limit is 100 requests per minute", "The rate limit is 60 requests per minute")
    assert r and r.startswith("numeric mismatch")
    assert detect.contradiction_reason("The rate limit is 100 requests", "The rate limit is 100 requests") is None


def test_antonym_rule() -> None:
    r = detect.contradiction_reason("The cache layer is enabled in staging", "The cache layer is disabled in staging")
    assert r and "enabled" in r


def test_unrelated_and_equal_texts_do_not_contradict() -> None:
    assert detect.contradiction_reason("Cats sleep a lot", "The invoice total was 40 dollars") is None
    assert detect.contradiction_reason("The sky is blue today", "The sky is blue today") is None


def test_duplicates_exact_and_near() -> None:
    items, vec = cands("Deployments run nightly at the main office", "deployments run nightly at the main office",
                       "Deployments run nightly at the main office.", "Quantum flux capacitor design notes")
    groups = detect.find_duplicates(items, vec, 0.9)
    assert len(groups) == 1
    ids, sim, method = groups[0]
    assert ids == ["00", "01", "02"] and sim >= 0.9 and method == "embedding-cosine"


def test_exact_hash_group_label() -> None:
    items = [detect.Cand("a", "same text here", "h"), detect.Cand("b", "same text here", "h")]
    assert detect.find_duplicates(items, np.zeros((0, 0)), 0.95) == [(["a", "b"], 1.0, "hash-exact")]


def test_contradictory_pair_is_not_a_duplicate() -> None:
    items, vec = cands("The service is enabled by default", "The service is not enabled by default")
    assert detect.find_duplicates(items, vec, 0.5) == []
    assert len(detect.find_contradictions(items, vec)) == 1
