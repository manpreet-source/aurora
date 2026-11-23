"""Trainer plugins. ONE real trainer (numpy softmax text classifier, CPU, demonstration scale) and an honest
`unavailable` GPU trainer. Models serialise to npz without pickle (loading never executes code)."""

from __future__ import annotations

import importlib.util
import io
import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

import numpy as np

from ..contracts.common import Availability
from ..contracts.intelligence import CancellationToken
from ..contracts.protocols import TrainerPlugin, TrainResult
from ..errors import Unavailable, ValidationFailed

_TOKEN = re.compile(r"[a-z0-9']+")
MAX_CELLS = 40_000_000  # train rows x vocab; beyond this is not "demonstration scale"


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.casefold())


class NumpySoftmaxTrainer:
    name = "numpy_softmax"
    requires_gpu = False
    description = ("Multinomial logistic regression on L2-normalised TF-IDF unigrams, minibatch SGD with L2, numpy only. "
                   "Demonstration scale: proves the pipeline end to end; not a production model.")
    DEFAULTS: dict[str, Any] = {"epochs": 60, "lr": 0.5, "l2": 1e-4, "seed": 0, "batch_size": 16,
                                "max_features": 5000, "patience": 15, "checkpoint_every": 20}
    config_schema: dict[str, Any] = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "epochs": {"type": "integer", "minimum": 1, "maximum": 500, "default": 60},
            "lr": {"type": "number", "exclusiveMinimum": 0, "maximum": 10, "default": 0.5},
            "l2": {"type": "number", "minimum": 0, "maximum": 1, "default": 1e-4},
            "seed": {"type": "integer", "default": 0},
            "batch_size": {"type": "integer", "minimum": 1, "maximum": 4096, "default": 16},
            "max_features": {"type": "integer", "minimum": 10, "maximum": 20000, "default": 5000},
            "patience": {"type": "integer", "minimum": 1, "maximum": 500, "default": 15},
            "checkpoint_every": {"type": "integer", "minimum": 1, "maximum": 500, "default": 20},
        },
    }
    _LIMITS: dict[str, tuple[float, float]] = {
        "epochs": (1, 500), "lr": (1e-9, 10), "l2": (0, 1), "batch_size": (1, 4096), "max_features": (10, 20000),
        "patience": (1, 500), "checkpoint_every": (1, 500)}

    def availability(self) -> Availability:
        return Availability.available

    def detail(self) -> str:
        return "CPU numpy; demonstration scale (bounded dataset size)."

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(config) - set(self.DEFAULTS))
        if unknown:
            raise ValidationFailed("Unknown trainer config keys", details={"unknown": unknown})
        out = {**self.DEFAULTS, **config}
        for k, v in out.items():
            if isinstance(v, bool) or not isinstance(v, int | float):
                raise ValidationFailed(f"config.{k} must be a number")
            if k in self._LIMITS and not (self._LIMITS[k][0] <= v <= self._LIMITS[k][1]):
                raise ValidationFailed(f"config.{k} out of range", details={"range": list(self._LIMITS[k])})
            if k not in ("lr", "l2") and int(v) != v:
                raise ValidationFailed(f"config.{k} must be an integer")
        return out

    # ---- features -------------------------------------------------------------------------------------------
    @staticmethod
    def _featurize(texts: list[str], vocab: dict[str, int], idf: np.ndarray) -> np.ndarray:
        x = np.zeros((len(texts), len(vocab)), dtype=np.float64)
        for i, t in enumerate(texts):
            for tok, c in Counter(tokenize(t)).items():
                j = vocab.get(tok)
                if j is not None:
                    x[i, j] = c
        x *= idf
        norms = np.linalg.norm(x, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return x / norms

    @staticmethod
    def _softmax(z: np.ndarray) -> np.ndarray:
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)

    @staticmethod
    def _dump(vocab_list: list[str], idf: np.ndarray, classes: list[str], w: np.ndarray, b: np.ndarray) -> bytes:
        buf = io.BytesIO()
        np.savez_compressed(buf, vocab=np.array(vocab_list, dtype=str), idf=idf, classes=np.array(classes, dtype=str),
                            w=w, b=b)
        return buf.getvalue()

    @staticmethod
    def _load(model_bytes: bytes) -> tuple[dict[str, int], np.ndarray, list[str], np.ndarray, np.ndarray]:
        z = np.load(io.BytesIO(model_bytes), allow_pickle=False)
        vocab_list = [str(s) for s in z["vocab"]]
        return ({t: i for i, t in enumerate(vocab_list)}, z["idf"], [str(c) for c in z["classes"]], z["w"], z["b"])

    def _metrics(self, x: np.ndarray, y: np.ndarray, w: np.ndarray, b: np.ndarray, n_classes: int,
                 unseen: int = 0) -> dict[str, float]:
        if len(y) == 0:
            return {"n": float(unseen), "accuracy": 0.0, "macro_f1": 0.0, "loss": float("nan"), "unseen_label_items": float(unseen)}
        p = self._softmax(x @ w + b)
        pred = p.argmax(axis=1)
        loss = float(-np.log(np.clip(p[np.arange(len(y)), y], 1e-12, None)).mean())
        f1s = []
        for c in range(n_classes):
            tp = float(((pred == c) & (y == c)).sum())
            fp = float(((pred == c) & (y != c)).sum())
            fn = float(((pred != c) & (y == c)).sum())
            f1s.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
        total = len(y) + unseen  # unseen-label items count as wrong predictions
        return {"n": float(total), "accuracy": float((pred == y).sum()) / total, "macro_f1": float(np.mean(f1s)),
                "loss": loss, "unseen_label_items": float(unseen)}

    def _encode(self, items: list[dict[str, Any]], vocab: dict[str, int], idf: np.ndarray,
                class_ix: dict[str, int]) -> tuple[np.ndarray, np.ndarray, int]:
        known = [it for it in items if it["label"] in class_ix]
        x = self._featurize([it["text"] for it in known], vocab, idf)
        y = np.array([class_ix[it["label"]] for it in known], dtype=np.int64)
        return x, y, len(items) - len(known)

    def evaluate(self, model_bytes: bytes, items: list[dict[str, Any]]) -> dict[str, float]:
        vocab, idf, classes, w, b = self._load(model_bytes)
        x, y, unseen = self._encode(items, vocab, idf, {c: i for i, c in enumerate(classes)})
        return self._metrics(x, y, w, b, len(classes), unseen)

    def train(self, train: list[dict[str, Any]], validation: list[dict[str, Any]], test: list[dict[str, Any]],
              config: dict[str, Any], *, on_epoch: Callable[[int, dict[str, float], bytes], None] | None = None,
              cancel: CancellationToken | None = None) -> TrainResult:
        cfg = self.validate_config(config)
        classes = sorted({it["label"] for it in train})
        if len(classes) < 2:
            raise ValidationFailed("Training split needs at least two labels")
        class_ix = {c: i for i, c in enumerate(classes)}
        df: Counter[str] = Counter()
        for it in train:
            df.update(set(tokenize(it["text"])))
        top = sorted(df.items(), key=lambda kv: (-kv[1], kv[0]))[: int(cfg["max_features"])]
        vocab_list = sorted(t for t, _ in top)
        vocab = {t: i for i, t in enumerate(vocab_list)}
        if not vocab:
            raise ValidationFailed("Training split has no tokens")
        if len(train) * len(vocab) > MAX_CELLS:
            raise ValidationFailed("Dataset exceeds demonstration scale for the numpy trainer")
        n = len(train)
        idf = np.array([math.log((1 + n) / (1 + df[t])) + 1.0 for t in vocab_list])
        xt, yt, _ = self._encode(train, vocab, idf, class_ix)
        xv, yv, uv = self._encode(validation, vocab, idf, class_ix)
        xe, ye, ue = self._encode(test, vocab, idf, class_ix)
        k = len(classes)
        w = np.zeros((len(vocab), k))
        b = np.zeros(k)
        rng = np.random.default_rng(int(cfg["seed"]))
        best: tuple[float, np.ndarray, np.ndarray, int] = (float("inf"), w.copy(), b.copy(), 0)
        bad, epochs_run, bs, lr, l2 = 0, 0, int(cfg["batch_size"]), float(cfg["lr"]), float(cfg["l2"])
        onehot = np.eye(k)[yt]
        for epoch in range(1, int(cfg["epochs"]) + 1):
            if cancel is not None:
                cancel.raise_if_cancelled()
            order = rng.permutation(n)
            for s in range(0, n, bs):
                ix = order[s: s + bs]
                p = self._softmax(xt[ix] @ w + b)
                g = (p - onehot[ix]) / len(ix)
                w -= lr * (xt[ix].T @ g + l2 * w)
                b -= lr * g.sum(axis=0)
            epochs_run = epoch
            mt = self._metrics(xt, yt, w, b, k)
            mv = self._metrics(xv, yv, w, b, k, uv)
            vloss = mv["loss"] if not math.isnan(mv["loss"]) else mt["loss"]
            if vloss < best[0] - 1e-6:
                best, bad = (vloss, w.copy(), b.copy(), epoch), 0
            else:
                bad += 1
            if on_epoch is not None and (epoch % int(cfg["checkpoint_every"]) == 0 or epoch == int(cfg["epochs"])):
                on_epoch(epoch, {"train_loss": mt["loss"], "train_accuracy": mt["accuracy"],
                                 "val_loss": mv["loss"], "val_accuracy": mv["accuracy"]},
                         self._dump(vocab_list, idf, classes, w, b))
            if bad >= int(cfg["patience"]):
                break
        _, bw, bb, best_epoch = best
        metrics: dict[str, Any] = {
            "train": self._metrics(xt, yt, bw, bb, k), "validation": self._metrics(xv, yv, bw, bb, k, uv),
            "test": self._metrics(xe, ye, bw, bb, k, ue), "best_epoch": best_epoch, "classes": classes,
            "vocab_size": len(vocab), "demonstration_scale": True,
            "note": "metrics are measured on the provided splits; demonstration scale, not a production claim"}
        return TrainResult(model_bytes=self._dump(vocab_list, idf, classes, bw, bb), metrics=metrics,
                           epochs_run=epochs_run, simulated=False)

    def predict(self, model_bytes: bytes, texts: list[str]) -> list[str]:
        vocab, idf, classes, w, b = self._load(model_bytes)
        p = self._softmax(self._featurize(texts, vocab, idf) @ w + b)
        return [classes[i] for i in p.argmax(axis=1)]


class GpuTransformerTrainer:
    """Placeholder that tells the truth: no CUDA GPU here and no GPU trainer is implemented."""

    name = "gpu_transformer_finetune"
    requires_gpu = True
    description = "Transformer fine-tuning on GPU. Not implemented in this build."
    config_schema: dict[str, Any] = {"type": "object", "properties": {}}

    def availability(self) -> Availability:
        return Availability.unavailable

    def detail(self) -> str:
        has_torch = importlib.util.find_spec("torch") is not None
        return ("unavailable: no CUDA GPU on this machine (Apple integrated GPU only per hardware audit), "
                + ("torch present but" if has_torch else "torch not installed and")
                + " no GPU trainer is implemented; no training was or will be simulated")

    def evaluate(self, model_bytes: bytes, items: list[dict[str, Any]]) -> dict[str, float]:
        raise Unavailable(self.detail())

    def train(self, train: list[dict[str, Any]], validation: list[dict[str, Any]], test: list[dict[str, Any]],
              config: dict[str, Any], *, on_epoch: Callable[[int, dict[str, float], bytes], None] | None = None,
              cancel: CancellationToken | None = None) -> TrainResult:
        raise Unavailable(self.detail())


BUILTIN_TRAINERS: dict[str, TrainerPlugin] = {
    NumpySoftmaxTrainer.name: NumpySoftmaxTrainer(), GpuTransformerTrainer.name: GpuTransformerTrainer()}  # type: ignore[dict-item]
