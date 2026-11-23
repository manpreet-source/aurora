"""In-process Prometheus-text metrics. Thread-safe; label cardinality is capped per metric (no label explosion)."""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass, field

MAX_SERIES_PER_METRIC = 200
OVERFLOW = "__overflow__"
DEFAULT_BUCKETS: tuple[float, ...] = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 120.0)

_NAME_RE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]*$")
_LABEL_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
LabelKey = tuple[tuple[str, str], ...]


@dataclass
class _Hist:
    buckets: tuple[float, ...]
    counts: list[int]
    total: float = 0.0
    n: int = 0


@dataclass
class _Metric:
    kind: str  # counter | gauge | histogram
    help: str = ""
    series: dict[LabelKey, float | _Hist] = field(default_factory=dict)


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._metrics: dict[str, _Metric] = {}

    def _get(self, name: str, kind: str, help_: str) -> _Metric:
        if not _NAME_RE.match(name):
            raise ValueError(f"invalid metric name: {name!r}")
        m = self._metrics.get(name)
        if m is None:
            m = self._metrics[name] = _Metric(kind, help_)
        elif m.kind != kind:
            raise ValueError(f"metric {name} already registered as {m.kind}")
        if help_ and not m.help:
            m.help = help_
        return m

    @staticmethod
    def _key(m: _Metric, labels: dict[str, object]) -> LabelKey:
        for k in labels:
            if not _LABEL_RE.match(k):
                raise ValueError(f"invalid label name: {k!r}")
        key: LabelKey = tuple(sorted((k, str(v)) for k, v in labels.items()))
        if key not in m.series and len(m.series) >= MAX_SERIES_PER_METRIC:
            return tuple((k, OVERFLOW) for k, _ in key)
        return key

    def inc(self, name: str, value: float = 1.0, *, help: str = "", **labels: object) -> None:  # noqa: A002
        if value < 0:
            raise ValueError("counters cannot decrease")
        with self._lock:
            m = self._get(name, "counter", help)
            key = self._key(m, labels)
            m.series[key] = float(m.series.get(key, 0.0)) + value  # type: ignore[arg-type]

    def set_gauge(self, name: str, value: float, *, help: str = "", **labels: object) -> None:  # noqa: A002
        with self._lock:
            m = self._get(name, "gauge", help)
            m.series[self._key(m, labels)] = float(value)

    def add_gauge(self, name: str, delta: float, *, help: str = "", **labels: object) -> None:  # noqa: A002
        with self._lock:
            m = self._get(name, "gauge", help)
            key = self._key(m, labels)
            m.series[key] = float(m.series.get(key, 0.0)) + delta  # type: ignore[arg-type]

    def observe(self, name: str, value: float, *, help: str = "",  # noqa: A002
                buckets: tuple[float, ...] = DEFAULT_BUCKETS, **labels: object) -> None:
        with self._lock:
            m = self._get(name, "histogram", help)
            key = self._key(m, labels)
            h = m.series.get(key)
            if h is None:
                h = m.series[key] = _Hist(tuple(sorted(buckets)), [0] * len(buckets))
            assert isinstance(h, _Hist)  # noqa: S101  # nosec B101
            for i, b in enumerate(h.buckets):
                if value <= b:
                    h.counts[i] += 1
            h.total += value
            h.n += 1

    def value(self, name: str, **labels: object) -> float | None:
        """Counter/gauge value (histograms: observation count); None if absent."""
        with self._lock:
            m = self._metrics.get(name)
            if m is None:
                return None
            v = m.series.get(tuple(sorted((k, str(x)) for k, x in labels.items())))
            if v is None:
                return None
            return float(v.n) if isinstance(v, _Hist) else float(v)

    def reset(self) -> None:
        with self._lock:
            self._metrics.clear()

    def render(self) -> str:
        out: list[str] = []
        with self._lock:
            for name in sorted(self._metrics):
                m = self._metrics[name]
                if m.help:
                    out.append(f"# HELP {name} {_esc_help(m.help)}")
                out.append(f"# TYPE {name} {m.kind}")
                for key in sorted(m.series):
                    v = m.series[key]
                    if isinstance(v, _Hist):
                        for b, c in zip(v.buckets, v.counts, strict=True):
                            out.append(f"{name}_bucket{_fmt(key, le=_num(b))} {c}")
                        out.append(f"{name}_bucket{_fmt(key, le='+Inf')} {v.n}")
                        out.append(f"{name}_sum{_fmt(key)} {_num(v.total)}")
                        out.append(f"{name}_count{_fmt(key)} {v.n}")
                    else:
                        out.append(f"{name}{_fmt(key)} {_num(v)}")
        return "\n".join(out) + "\n"


def _esc_help(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\n", "\\n")


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _fmt(key: LabelKey, **extra: str) -> str:
    items = [*key, *extra.items()]
    return "{" + ",".join(f'{k}="{_esc(v)}"' for k, v in items) + "}" if items else ""


def _num(v: float) -> str:
    if math.isinf(v):
        return "+Inf" if v > 0 else "-Inf"
    return repr(float(v)) if not float(v).is_integer() else str(int(v))


REGISTRY = Registry()


def inc(name: str, value: float = 1.0, **labels: object) -> None:
    REGISTRY.inc(name, value, **labels)  # type: ignore[arg-type]  # mypy: **object may bind help=; labels are never help


def observe(name: str, value: float, **labels: object) -> None:
    REGISTRY.observe(name, value, **labels)  # type: ignore[arg-type]  # mypy: **object may bind help=/buckets=; labels are never those


def set_gauge(name: str, value: float, **labels: object) -> None:
    REGISTRY.set_gauge(name, value, **labels)  # type: ignore[arg-type]  # mypy: **object may bind help=; labels are never help


def render() -> str:
    return REGISTRY.render()
