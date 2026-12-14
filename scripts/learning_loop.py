#!/usr/bin/env python3
"""Continuous, bounded learning loop for a running Aurora (stdlib only; talks to Aurora's own HTTP API).

What "learning" means here (honest version): the model's weights do NOT change. Aurora's knowledge base grows:
each cycle takes the next topic, searches the open scholarly indexes Aurora already integrates (OpenAlex, Crossref,
PubMed, arXiv), and ingests title + abstract + citation metadata as documents. Chat/search can then retrieve them with
citations. Everything goes through Aurora's normal gates: documents pipeline (prompt-injection rejection, dedupe, licence
and provenance fields, embedding), tenant isolation, emergency STOP (HTTP 423 pauses the loop), rate limits, audit log.

Self-improvement loop (honest version): every --eval-every topics it runs ONE small eval-bench suite through Aurora's own
/eval API (rotating through the *-basic suites), records the score trend in the state file, and when a suite scores below
WEAK_BELOW it queues targeted study topics for that skill area at the front of the topic list. So Aurora measures itself,
finds its weak areas and grows its knowledge base there. Weights and code are never modified; any config/prompt change would
need a human.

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
import urllib.parse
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
EVAL_SUITES = ["math-basic", "reasoning-basic", "coding-basic", "retrieval-basic", "tool-use-basic", "error-recovery-basic", "long-horizon-basic"]
WEAK_BELOW = 0.6
WEAK_TOPICS = {  # weak suite -> study topics queued (open scholarly sources only)
    "math-basic": ["mathematical reasoning in language models", "symbolic algebra solvers"],
    "reasoning-basic": ["logical reasoning in large language models", "chain of thought prompting"],
    "coding-basic": ["code generation language models evaluation", "unit test generation"],
    "retrieval-basic": ["dense retrieval question answering", "retrieval augmented generation evaluation"],
    "tool-use-basic": ["tool use in language model agents", "function calling reliability"],
    "error-recovery-basic": ["error recovery in autonomous agents", "self-correction of language models"],
    "long-horizon-basic": ["long horizon planning with language models", "agent memory and state tracking"],
}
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
        req = urllib.request.Request(self.base + path, method=method, headers={"Content-Type": "application/json", "X-CSRF-Token": self.csrf},  # noqa: S310 - base URL validated in main()
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with self.op.open(req, timeout=60) as r:  # noqa: S310 - base URL validated as https or loopback in main()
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
    print(f"[{time.strftime('%FT%T')}] {msg}".replace("\n", " ")[:400], flush=True)


def save_atomic(path: str, obj: object) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def clean_topics(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return list(DEFAULT_TOPICS)
    out = [t.strip() for t in raw if isinstance(t, str) and 1 <= len(t.strip()) <= 300]
    return out or list(DEFAULT_TOPICS)


def http_url(u: object) -> str | None:
    return u[:1000] if isinstance(u, str) and u.lower().startswith(("http://", "https://")) else None


def load_json(path: str, default: object) -> object:
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def cycle(api: Api, topic: str, seen: dict, stats: dict, year_from: int | None) -> tuple[str, float]:
    """Returns (status, extra_wait_seconds); status is 'ok', 'stopped' or 'backoff'."""
    body: dict = {"query": topic, "sources": SOURCES, "limit": 5}
    if year_from:
        body["year_from"] = year_from
    code, res = api.call("POST", "/api/v1/research/sources/search", body)
    if code == 423:
        return "stopped", 0
    if code != 200 or not isinstance(res, dict):
        log(f"search {topic!r} failed: {code}")
        return "backoff", 0
    extra = 0.0
    for e in res.get("errors") or []:
        if isinstance(e, dict):
            k = f"{e.get('source')}:{e.get('status')}"
            stats["source_errors"][k] = stats["source_errors"].get(k, 0) + 1
            if e.get("status") == "rate_limited":
                extra = max(extra, min(float(e.get("retry_after_seconds") or 60), 900))
    added = skipped = 0
    for r in res.get("results", []):
        key = f"{r.get('source')}:{r.get('external_id')}"
        text = (r.get("abstract") or "").strip()
        if key in seen or len(text) < 200:
            skipped += 1
            continue
        pub = str(r.get("published_date") or "")
        meta = {"source_url": http_url(r.get("url") or r.get("doi_url")), "publication_date": pub if len(pub) == 10 else None,
                "reliability": RELIABILITY.get(r.get("source"), 0.5), "authors": [str(x)[:200] for x in (r.get("authors") or [])[:50]]}
        if r.get("license"):
            meta["license"] = str(r["license"])[:200]  # never guessed: only copied when the source states it
        doc = {"title": (r.get("title") or key)[:300], "text": text[:50000], "collection": "auto-" + topic[:40].replace(" ", "-"),
               "source": {k: v for k, v in meta.items() if v is not None}}
        code, out = api.call("POST", "/api/v1/documents", doc)
        if code == 423:
            return "stopped", 0
        if code in (200, 201, 202):
            seen[key] = 1
            added += 1
            with open(os.path.join(DATA, "knowledge.jsonl"), "a") as kf:  # durable copy: lets a fresh instance restore what was learned
                kf.write(json.dumps(doc) + "\n")
        elif code in (400, 413, 422):  # terminal: this item can never be accepted; do not re-POST it every pass
            seen[key] = 1
            skipped += 1
            log(f"ingest rejected {key!r}: {code}")
        elif code in (0, 429) or code >= 500:
            stats["ingested"] += added
            log(f"ingest {key!r} got {code}; ending cycle")
            return "backoff", extra
        else:
            skipped += 1
        time.sleep(1.0)
    stats["ingested"] += added
    stats["skipped"] += skipped
    stats["topics_done"] += 1
    log(f"topic {topic!r}: +{added} ingested, {skipped} skipped (total {stats['ingested']})")
    return "ok", extra


def self_eval(api: Api, state: dict, topics_path: str) -> None:
    """One bounded self-measurement. Returns quietly on any problem; never raises."""
    n = int(state.get("eval_n", 0))
    suite = EVAL_SUITES[n % len(EVAL_SUITES)]
    state["eval_n"] = n + 1
    code, run = api.call("POST", "/api/v1/eval/runs", {"suite_keys": [suite], "limit_items": 3, "label": "self-improve"})
    if code != 202 or not isinstance(run, dict) or not run.get("id"):
        log(f"self-eval {suite}: could not start ({code})")
        return
    out: object = {}
    for _ in range(120):  # up to ~10 min: a CPU model is slow
        if stop:
            return
        time.sleep(5)
        c, out = api.call("GET", f"/api/v1/eval/runs/{run['id']}")
        if c == 200 and isinstance(out, dict) and out.get("state") in ("completed", "failed", "cancelled"):
            break
    if not isinstance(out, dict) or out.get("state") != "completed":
        log(f"self-eval {suite}: did not finish")
        return
    sc = next((x for x in out.get("scores") or [] if isinstance(x, dict) and x.get("suite_key") == suite), {})
    score = sc.get("score")
    if score is None or not sc.get("executed"):
        log(f"self-eval {suite}: no score")
        return
    hist = state.setdefault("eval_history", [])
    hist.append({"at": time.strftime("%FT%TZ", time.gmtime()), "suite": suite, "score": round(float(score), 3), "model": out.get("model_label"),
                 "simulated": bool(out.get("simulated"))})
    del hist[:-200]
    recent = [h["score"] for h in hist if h["suite"] == suite][-3:]
    log(f"self-eval {suite}: {score:.2f} (model {out.get('model_label')}); recent {recent}")
    if float(score) < WEAK_BELOW and suite in WEAK_TOPICS and not out.get("simulated"):
        cur = clean_topics(load_json(topics_path, DEFAULT_TOPICS))
        add = [t for t in WEAK_TOPICS[suite] if t not in cur]
        if add:
            save_atomic(topics_path, (add + cur)[:100])
            state["next"] = 0  # study the new weak-area topics first
            log(f"weak area {suite}: queued study topics {add}")


def replay(api: Api, path: str) -> None:
    """Re-ingest a saved knowledge.jsonl into a fresh Aurora (same gates as live ingestion; duplicates are rejected by dedupe)."""
    ok = bad = 0
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        log("replay: no saved knowledge")
        return
    for ln in lines:
        try:
            doc = json.loads(ln)
        except ValueError:
            continue
        code, _ = api.call("POST", "/api/v1/documents", doc)
        if code in (200, 201, 202):
            ok += 1
        else:
            bad += 1
        if code in (0, 429) or code >= 500:
            time.sleep(2)
    log(f"replay: {ok} restored, {bad} skipped/rejected")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--creds", default=os.path.join(DATA, "live-credentials"))
    ap.add_argument("--minutes", type=float, default=5.0, help="pause between topics (minimum 1)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--replay", action="store_true", help="restore backend/data/knowledge.jsonl into this Aurora, then exit")
    ap.add_argument("--eval-every", type=int, default=6, help="run one self-eval every N topics (0 = never)")
    a = ap.parse_args()
    host = urllib.parse.urlparse(a.api)
    if not (host.scheme == "https" or host.hostname in ("127.0.0.1", "localhost", "::1")):
        raise SystemExit("--api must be https or loopback (the password is sent in clear otherwise)")
    a.minutes = max(1.0, a.minutes)
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    with open(a.creds) as cf:
        creds = dict(ln.strip().split("=", 1) for ln in cf if "=" in ln)
    api = Api(a.api, creds["email"], creds["password"])
    if a.replay:
        api.login()
        replay(api, os.path.join(DATA, "knowledge.jsonl"))
        return
    tpath, spath, stop_file = os.path.join(DATA, "learning_topics.json"), os.path.join(DATA, "learning_state.json"), os.path.join(DATA, "learning.stop")
    if not os.path.exists(tpath):
        save_atomic(tpath, DEFAULT_TOPICS)
    raw = load_json(spath, {})
    state = raw if isinstance(raw, dict) else {}
    old = state.get("seen", [])
    seen: dict = dict.fromkeys(old if isinstance(old, list) else [], 1)  # insertion-ordered: oldest dropped first
    stats = state.get("stats") if isinstance(state.get("stats"), dict) else {}
    stats = {"ingested": 0, "skipped": 0, "topics_done": 0, "source_errors": {}, **stats}
    try:
        idx = int(state.get("next", 0))
    except (TypeError, ValueError):
        idx = 0
    ehist = state.get("eval_history") if isinstance(state.get("eval_history"), list) else []
    passes, wait, fails = int(state.get("passes", 0)) if isinstance(state.get("passes", 0), int) else 0, 0.0, 0
    log(f"learning loop started; {len(seen)} known items; pause {a.minutes} min between topics")
    while not stop and not os.path.exists(stop_file):
        try:
            if not api.csrf:
                api.login()
            topics = clean_topics(load_json(tpath, DEFAULT_TOPICS))
            topic = topics[idx % len(topics)]
            # each full pass over the topics asks for newer results (year window moves back) so later passes are not no-ops
            year_from = None if passes == 0 else max(1990, time.gmtime().tm_year - 1 - passes * 2)
            status, extra = cycle(api, topic, seen, stats, year_from)
        except SystemExit:
            status, extra = "backoff", 0  # login refused/unreachable: keep the process alive and retry later
        if status == "ok":
            fails, wait = 0, a.minutes * 60 + extra
            idx += 1
            if idx % len(topics) == 0:
                passes += 1
            if a.eval_every > 0 and stats["topics_done"] % a.eval_every == 0:
                es = {"eval_n": state.get("eval_n", 0), "eval_history": ehist}
                try:
                    self_eval(api, es, tpath)
                except Exception as e:  # noqa: BLE001 - measurement must never kill the loop
                    log(f"self-eval error: {type(e).__name__}")
                state["eval_n"] = es["eval_n"]
                if "next" in es:
                    idx = es["next"]
        elif status == "stopped":
            fails += 1
            wait = min(60 * 2 ** min(fails, 5), 1800)
            log(f"system STOP engaged; pausing {int(wait)} s")
        else:
            fails += 1
            wait = min(max(wait * 2, 60), 1800) + extra
            if fails >= 5:  # a topic that keeps failing must not wedge the loop
                log(f"skipping topic after {fails} consecutive failures")
                idx, fails = idx + 1, 0
        while len(seen) > 50000:
            seen.pop(next(iter(seen)))
        save_atomic(spath, {"seen": list(seen), "stats": stats, "next": idx, "passes": passes, "eval_n": state.get("eval_n", 0), "eval_history": ehist})
        if a.once:
            break
        for _ in range(int(wait)):
            if stop or os.path.exists(stop_file):
                break
            time.sleep(1)
    log("learning loop stopped")


if __name__ == "__main__":
    sys.exit(main())
