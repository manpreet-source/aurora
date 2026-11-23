"""Pure calibration math: reliability bins, ECE, Brier. No I/O."""

from __future__ import annotations

from collections.abc import Sequence

from ..contracts.cognitive import ReliabilityBin

N_BINS = 10
DEFAULT_MIN_SAMPLES = 20


def reliability_bins(pairs: Sequence[tuple[float, bool]], n_bins: int = N_BINS) -> list[ReliabilityBin]:
    """Equal-width bins over [0, 1]; the top bin includes 1.0."""
    buckets: list[list[tuple[float, bool]]] = [[] for _ in range(n_bins)]
    for conf, ok in pairs:
        buckets[min(int(conf * n_bins), n_bins - 1)].append((conf, ok))
    out: list[ReliabilityBin] = []
    for i, b in enumerate(buckets):
        out.append(ReliabilityBin(
            lower=round(i / n_bins, 4), upper=round((i + 1) / n_bins, 4), count=len(b),
            mean_confidence=(sum(c for c, _ in b) / len(b)) if b else None,
            accuracy=(sum(1 for _, ok in b if ok) / len(b)) if b else None))
    return out


def ece(bins: Sequence[ReliabilityBin], n: int) -> float | None:
    if n == 0:
        return None
    return sum(b.count / n * abs((b.accuracy or 0.0) - (b.mean_confidence or 0.0)) for b in bins if b.count)


def brier(pairs: Sequence[tuple[float, bool]]) -> float | None:
    if not pairs:
        return None
    return sum((c - (1.0 if ok else 0.0)) ** 2 for c, ok in pairs) / len(pairs)
