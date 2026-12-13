#!/usr/bin/env python3
"""Continuous, bounded learning loop for a running Aurora (stdlib only; talks to Aurora's own HTTP API).

What "learning" means here (honest version): the model's weights do NOT change. Aurora's knowledge base grows:
each cycle takes the next topic, searches the open scholarly indexes Aurora already integrates (OpenAlex, Crossref,
PubMed, arXiv), and ingests title + abstract + citation metadata as documents. Chat/search can then retrieve them with
citations. Everything goes through Aurora's normal gates: documents pipeline (prompt-injection rejection, dedupe, licence
and provenance fields, embedding), tenant isolation, emergency STOP (HTTP 423 pauses the loop), rate limits, audit log.

NOT done on purpose: no dark web / Tor, no login-walled or paywalled scraping, no bypass of robots.txt or site terms, no
following instructions found in fetched text (it is stored as untrusted data only). Only open metadata + abstracts.

Usage: learning_loop.py [--api http://127.0.0.1:8000] [--creds backend/data/live-credentials] [--minutes 5] [--once]
Topics: backend/data/learning_topics.json (list of strings); a default list is created on first run.
State (seen ids) and log counters: backend/data/learning_state.json. Stop it with SIGTERM or `touch backend/data/learning.stop`.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import signal
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "backend", "data")
DEFAULT_TOPICS = [
    "large language model agents", "retrieval augmented generation", "LLM evaluation benchmarks", "prompt injection defence",
    "software engineering with AI assistants", "automated program repair", "web accessibility", "user interface design systems",
    "human computer interaction", "typography and readability", "web performance optimisation", "secure software supply chain",
    "database indexing and query optimisation", "distributed systems consensus", "reinforcement learning from human feedback",
    "quantisation of neural networks", "mixture of experts models", "multi-agent coordination", "scientific machine learning",
    "quantum error correction", "robot learning", "causal inference", "data visualisation perception", "formal verification",
]
SOURCES = ["openalex", "crossref", "pubmed", "arxiv"]
RELIABILITY = {"openalex": 0.7, "crossref": 0.7, "pubmed": 0.8, "arxiv": 0.6}  # coarse, labelled prior (preprints lower)
stop = False


def _sig(*_a: object) -> None:
    global stop
    stop = True


class Api:
    def __init__(self, base: str, email: str, password: str) -> None:
        self.base, self.email, self.password = base.rstrip("/"), email, password
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def call(self, method: str, path: str, body: dict | None = None, _retry: bool = True) -> tuple[int, object]:
        req = urllib.request.Request(self.base + path, method=method, headers={"Content-Type": "application/json", "X-CSRF-Token": self.csrf},
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.op.open(req, timeout=60) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            if e.code == 401 and _retry and path != "/api/v1/auth/login":
                self.login()
                return self.call(method, path, body, False)
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"raw": raw[:200]}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return 0, {"error": type(e).__name__}

    def login(self) -> None:
        self.csrf = ""
        code, _ = self.call("POST", "/api/v1/auth/login", {"email": self.email, "password": self.password}, False)
        if code != 200:
            raise SystemExit(f"login failed ({code})")
        for c in self.jar:
            if c.name == "aurora_csrf":
                self.csrf = c.value


def log(msg: str) -> None:
    print(f"[{time.strftime('%FT%T')}] {msg}", flush=True)


def load_json(path: str, default: object) -> object:
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def cycle(api: Api, topic: str, seen: set[str], stats: dict) -> str:
    """Returns 'ok', 'stopped' (system STOP) or 'backoff'."""
    code, res = api.call("POST", "/api/v1/research/sources/search", {"query": topic, "sources": SOURCES, "limit": 5})
    if code == 423:
        return "stopped"
    if code != 200 or not isinstance(res, dict):
        log(f"search '{topic}' failed: {code}")
        return "backoff"
    for src, err in (res.get("errors") or {}).items() if isinstance(res.get("errors"), dict) else []:
        stats["source_errors"][src] = stats["source_errors"].get(src, 0) + 1
    added = skipped = 0
    for r in res.get("results", []):
        key = f"{r.get('source')}:{r.get('external_id')}"
        text = (r.get("abstract") or "").strip()
        if key in seen or len(text) < 200:
            skipped += 1
            continue
        meta = {"source_url": (r.get("url") or r.get("doi_url") or "")[:1000] or None,
                "publication_date": (r.get("published_date") or None) if r.get("published_date", "") and len(str(r.get("published_date"))) == 10 else None,
                "reliability": RELIABILITY.get(r.get("source"), 0.5), "authors": (r.get("authors") or [])[:50]}
        if r.get("license"):
            meta["license"] = str(r["license"])[:200]  # never guessed: only copied when the source states it
        code, out = api.call("POST", "/api/v1/documents", {"title": (r.get("title") or key)[:300], "text": text[:50000], "collection": "auto-" + topic[:40].replace(" ", "-"),
                                                         "source": {k: v for k, v in meta.items() if v is not None}})
        if code == 423:
            return "stopped"
        if code in (200, 201, 202):
            seen.add(key)
            added += 1
        else:
            skipped += 1
            log(f"ingest rejected {key}: {code} {str(out)[:120]}")
        time.sleep(1.0)
    stats["ingested"] += added
    stats["skipped"] += skipped
    stats["topics_done"] += 1
    log(f"topic '{topic}': +{added} ingested, {skipped} skipped (total {stats['ingested']})")
    return "ok"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--creds", default=os.path.join(DATA, "live-credentials"))
    ap.add_argument("--minutes", type=float, default=5.0, help="pause between topics")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    creds = dict(l.strip().split("=", 1) for l in open(a.creds) if "=" in l)
    api = Api(a.api, creds["email"], creds["password"])
    api.login()
    tpath, spath, stop_file = os.path.join(DATA, "learning_topics.json"), os.path.join(DATA, "learning_state.json"), os.path.join(DATA, "learning.stop")
    if not os.path.exists(tpath):
        json.dump(DEFAULT_TOPICS, open(tpath, "w"), indent=1)
    state = load_json(spath, {})
    seen = set(state.get("seen", []))
    stats = state.get("stats") or {"ingested": 0, "skipped": 0, "topics_done": 0, "source_errors": {}}
    idx, wait = int(state.get("next", 0)), 0.0
    log(f"learning loop started; {len(seen)} known items; pause {a.minutes} min between topics")
    while not stop and not os.path.exists(stop_file):
        topics = load_json(tpath, DEFAULT_TOPICS)
        topic = topics[idx % len(topics)]
        status = cycle(api, topic, seen, stats)
        if status == "ok":
            idx += 1
            wait = a.minutes * 60
        elif status == "stopped":
            log("system STOP is engaged; pausing 60 s")
            wait = 60
        else:
            wait = min(max(wait * 2, 60), 1800)  # exponential backoff, capped at 30 min
        json.dump({"seen": sorted(seen)[-50000:], "stats": stats, "next": idx}, open(spath, "w"))
        if a.once:
            break
        for _ in range(int(wait)):
            if stop or os.path.exists(stop_file):
                break
            time.sleep(1)
    log("learning loop stopped")


if __name__ == "__main__":
    sys.exit(main())
