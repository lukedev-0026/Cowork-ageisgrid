"""Regression tests for INC-2026-02-A: histogram memory growth.

A weekend soak observed ~38M dispatch latencies and the process grew past
6 GiB because histograms kept every sample. Aggregates must stay exact while
retained samples stay bounded.
"""

import pytest

from aegisgrid.observability.metrics import DEFAULT_WINDOW, Histogram, MetricsRegistry


def test_retained_samples_are_bounded():
    histogram = Histogram("latency", window=512)
    for i in range(100_000):
        histogram.observe(i % 977)
    assert histogram.retained_samples == 512
    assert histogram.count == 100_000


def test_aggregates_stay_exact_beyond_the_window():
    histogram = Histogram("latency", window=8)
    values = list(range(1, 1001))
    for value in values:
        histogram.observe(value)
    assert histogram.count == 1000
    assert histogram.total == sum(values)
    assert histogram.mean() == pytest.approx(sum(values) / 1000)
    assert histogram.minimum == 1
    assert histogram.maximum == 1000


def test_percentiles_reflect_recent_window():
    histogram = Histogram("latency", window=10)
    for _ in range(100):
        histogram.observe(5.0)
    for _ in range(10):
        histogram.observe(50.0)  # the window now holds only the spike
    assert histogram.percentile(50) == 50.0


def test_default_window_is_applied():
    registry = MetricsRegistry()
    histogram = registry.histogram("x")
    for i in range(DEFAULT_WINDOW * 3):
        histogram.observe(i)
    assert histogram.retained_samples == DEFAULT_WINDOW


def test_window_validation():
    with pytest.raises(ValueError):
        Histogram("bad", window=0)


def test_empty_histogram_min_max_safe():
    histogram = Histogram("empty")
    assert histogram.minimum == 0.0
    assert histogram.maximum == 0.0
    assert histogram.percentile(99) == 0.0


def test_snapshot_still_reports_full_count():
    registry = MetricsRegistry()
    histogram = registry.histogram("lat")
    for i in range(10_000):
        histogram.observe(float(i % 100))
    snapshot = registry.snapshot()
    assert snapshot["histograms"]["lat"]["count"] == 10_000
