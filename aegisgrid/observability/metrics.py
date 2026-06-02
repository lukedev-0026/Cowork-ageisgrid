"""Operational metrics.

Counters for throughput (incidents created, dispatches, retries), gauges for
levels (queue depth, hospital occupancy), histograms for distributions
(dispatch latency, replay lag). The registry is process-local and snapshots
to a JSON-safe dict for dashboards and tests.
"""

from __future__ import annotations

from collections import deque

# Long-running simulations observed ~38M dispatch latencies in a weekend
# soak; keeping every sample grew the process past 6 GiB (INC-2026-02-A).
# Aggregates (count/total/min/max) stay exact forever; percentiles are
# computed over a bounded window of the most recent observations.
DEFAULT_WINDOW = 4096


class Counter:
    def __init__(self, name: str) -> None:
        self.name = name
        self.value = 0

    def inc(self, amount: int = 1) -> None:
        if amount < 0:
            raise ValueError("counters only go up")
        self.value += amount


class Gauge:
    def __init__(self, name: str) -> None:
        self.name = name
        self.value = 0.0

    def set(self, value: float) -> None:
        self.value = float(value)

    def add(self, delta: float) -> None:
        self.value += delta


class Histogram:
    def __init__(self, name: str, window: int = DEFAULT_WINDOW) -> None:
        if window < 1:
            raise ValueError("histogram window must be >= 1")
        self.name = name
        self.window = window
        self._recent: deque[float] = deque(maxlen=window)
        self._count = 0
        self._total = 0.0
        self._min: float | None = None
        self._max: float | None = None

    def observe(self, value: float) -> None:
        value = float(value)
        self._recent.append(value)
        self._count += 1
        self._total += value
        self._min = value if self._min is None else min(self._min, value)
        self._max = value if self._max is None else max(self._max, value)

    @property
    def count(self) -> int:
        return self._count

    @property
    def total(self) -> float:
        return self._total

    @property
    def minimum(self) -> float:
        return self._min if self._min is not None else 0.0

    @property
    def maximum(self) -> float:
        return self._max if self._max is not None else 0.0

    @property
    def retained_samples(self) -> int:
        return len(self._recent)

    def mean(self) -> float:
        """Exact mean over every observation ever made."""
        return self._total / self._count if self._count else 0.0

    def percentile(self, pct: float) -> float:
        """Percentile over the most recent ``window`` observations."""
        if not self._recent:
            return 0.0
        if not 0.0 <= pct <= 100.0:
            raise ValueError("percentile must be within [0, 100]")
        ordered = sorted(self._recent)
        index = min(len(ordered) - 1, max(0, round(pct / 100.0 * (len(ordered) - 1))))
        return ordered[index]


class MetricsRegistry:
    def __init__(self) -> None:
        self._counters: dict[str, Counter] = {}
        self._gauges: dict[str, Gauge] = {}
        self._histograms: dict[str, Histogram] = {}

    def counter(self, name: str) -> Counter:
        return self._counters.setdefault(name, Counter(name))

    def gauge(self, name: str) -> Gauge:
        return self._gauges.setdefault(name, Gauge(name))

    def histogram(self, name: str) -> Histogram:
        return self._histograms.setdefault(name, Histogram(name))

    def snapshot(self) -> dict:
        return {
            "counters": {n: c.value for n, c in sorted(self._counters.items())},
            "gauges": {n: g.value for n, g in sorted(self._gauges.items())},
            "histograms": {
                n: {
                    "count": h.count,
                    "mean": h.mean(),
                    "p50": h.percentile(50),
                    "p95": h.percentile(95),
                    "p99": h.percentile(99),
                }
                for n, h in sorted(self._histograms.items())
            },
        }
