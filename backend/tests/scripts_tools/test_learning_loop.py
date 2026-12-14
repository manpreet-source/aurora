"""learning_loop.py: weak-area queueing and knowledge replay (fake API, no network)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("learning_loop", Path(__file__).resolve().parents[3] / "scripts" / "learning_loop.py")
assert SPEC is not None and SPEC.loader is not None
ll = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ll)


class FakeApi:
    def __init__(self, score: float, simulated: bool = False) -> None:
        self.score, self.simulated = score, simulated
        self.posted: list[dict] = []

    def call(self, method, path, body=None, _retry=True):
        if method == "POST" and path.endswith("/eval/runs"):
            return 202, {"id": "r1"}
        if method == "GET" and "/eval/runs/" in path:
            suite = ll.EVAL_SUITES[0]
            return 200, {"state": "completed", "model_label": "m", "simulated": self.simulated,
                         "scores": [{"suite_key": suite, "score": self.score, "executed": 3}]}
        if method == "POST" and path.endswith("/documents"):
            self.posted.append(body)
            return 201, {}
        return 404, {}


def _run(tmp_path, monkeypatch, score, simulated=False):
    monkeypatch.setattr(ll.time, "sleep", lambda *_: None)
    tp = tmp_path / "topics.json"
    tp.write_text(json.dumps(["existing topic"]))
    state: dict = {}
    ll.self_eval(FakeApi(score, simulated), state, str(tp))
    return state, json.loads(tp.read_text())


def test_weak_suite_queues_study_topics_first(tmp_path, monkeypatch):
    state, topics = _run(tmp_path, monkeypatch, 0.2)
    assert topics[0] in ll.WEAK_TOPICS[ll.EVAL_SUITES[0]] and topics[-1] == "existing topic"
    assert state["next"] == 0 and state["eval_history"][-1]["score"] == 0.2


def test_good_score_changes_nothing(tmp_path, monkeypatch):
    state, topics = _run(tmp_path, monkeypatch, 0.9)
    assert topics == ["existing topic"] and "next" not in state


def test_simulated_model_never_drives_learning(tmp_path, monkeypatch):
    _, topics = _run(tmp_path, monkeypatch, 0.0, simulated=True)
    assert topics == ["existing topic"]


def test_replay_restores_saved_documents(tmp_path):
    f = tmp_path / "k.jsonl"
    f.write_text(json.dumps({"title": "t", "text": "x" * 300}) + "\nnot json\n")
    api = FakeApi(1.0)
    ll.replay(api, str(f))
    assert len(api.posted) == 1 and api.posted[0]["title"] == "t"
