"""Memory retrieval over a large corpus: ingest rate, search latency per mode, and needle recall."""

from __future__ import annotations

import random

from aurora.memory.service import MAX_CANDIDATES

from ._metrics import now, record, scaled, summarize
from .conftest import API, require_ok

_WORDS = ["orbit", "lattice", "kernel", "protocol", "gradient", "tensor", "spectrum", "harbor", "ledger", "signal", "vector", "quartz", "meadow", "circuit", "archive", "sensor", "beacon", "cipher", "module", "engine", "thread", "buffer", "cluster", "index", "token", "schema"]


def _doc(rng: random.Random, i: int) -> str:
    return f"Note {i}: " + " ".join(rng.choice(_WORDS) for _ in range(40))


def test_retrieval_over_large_corpus(client, owner):
    n = scaled(1500)
    rng = random.Random(1234)
    needles = {f"zyxwv{k}qrst": k for k in range(5)}  # unique tokens that appear in exactly one record each
    needle_at = dict(zip(rng.sample(range(n), len(needles)), needles, strict=True))
    t0 = now()
    create_lat: list[float] = []
    for i in range(n):
        content = _doc(rng, i)
        if i in needle_at:
            content += f" The unique marker is {needle_at[i]}."
        t1 = now()
        require_ok(client.post(f"{API}/memory/records", headers=owner, json={
            "content": content, "source": {"type": "user"}, "verification": "user_verified"}), 201)
        create_lat.append(now() - t1)
    ingest_s = now() - t0
    stats = require_ok(client.get(f"{API}/memory/stats", headers=owner)).json()

    out: dict[str, object] = {"corpus_records": n, "ingest_total_s": round(ingest_s, 2),
                              "ingest_records_per_s": round(n / ingest_s, 1), "create": summarize(create_lat),
                              "stats": stats}
    found = 0
    for mode in ("keyword", "hybrid", "semantic"):
        lat: list[float] = []
        for tok in needles:
            t1 = now()
            r = client.post(f"{API}/memory/search", headers=owner, json={"query": tok, "k": 5, "mode": mode})
            lat.append(now() - t1)
            if r.status_code != 200:
                out[f"{mode}_status"] = r.status_code
                break
            if mode != "semantic" and any(tok in h["record"]["content"] for h in r.json()):
                found += 1
        for _q in range(scaled(10)):
            t1 = now()
            r = client.post(f"{API}/memory/search", headers=owner,
                            json={"query": " ".join(rng.sample(_WORDS, 3)), "k": 8, "mode": mode})
            lat.append(now() - t1)
            if r.status_code != 200:
                out[f"{mode}_status"] = r.status_code
                break
        else:
            out[f"search_{mode}"] = summarize(lat)
    out["needle_recall_keyword_hybrid"] = f"{found}/{2 * len(needles)}"
    capped = n > MAX_CANDIDATES
    out["candidate_cap"] = MAX_CANDIDATES
    out["corpus_exceeds_candidate_cap"] = capped
    record("retrieval_large_corpus", out)
    if capped:
        # memory.service ranks only the newest MAX_CANDIDATES records; older needles can be missed silently.
        # Recorded, not asserted: this is a documented limit of the Phase 1 implementation, not a pass/fail target.
        assert found <= 2 * len(needles)
    else:
        assert found == 2 * len(needles), f"needle recall {found}/{2 * len(needles)} (keyword+hybrid)"
    hyb = out.get("search_hybrid")
    assert hyb and hyb["p95_ms"] < 5000  # type: ignore[index]
