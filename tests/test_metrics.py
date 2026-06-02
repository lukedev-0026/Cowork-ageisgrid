import pytest

from aegisgrid.observability.metrics import MetricsRegistry


def test_counter_increments_and_rejects_negatives():
    registry = MetricsRegistry()
    counter = registry.counter("dispatches")
    counter.inc()
    counter.inc(4)
    assert counter.value == 5
    with pytest.raises(ValueError):
        counter.inc(-1)


def test_same_name_returns_same_instrument():
    registry = MetricsRegistry()
    assert registry.counter("a") is registry.counter("a")
    assert registry.gauge("b") is registry.gauge("b")
    assert registry.histogram("c") is registry.histogram("c")


def test_gauge_set_and_add():
    registry = MetricsRegistry()
    gauge = registry.gauge("queue_depth")
    gauge.set(10)
    gauge.add(-3)
    assert gauge.value == 7.0


def test_histogram_mean_and_percentiles():
    registry = MetricsRegistry()
    latency = registry.histogram("dispatch_latency")
    for value in (10, 20, 30, 40, 50, 60, 70, 80, 90, 100):
        latency.observe(value)
    assert latency.mean() == pytest.approx(55.0)
    assert latency.percentile(50) == 50
    assert latency.percentile(100) == 100
    assert latency.percentile(0) == 10


def test_empty_histogram_is_safe():
    registry = MetricsRegistry()
    empty = registry.histogram("nothing")
    assert empty.mean() == 0.0
    assert empty.percentile(99) == 0.0


def test_percentile_bounds_validated():
    registry = MetricsRegistry()
    histogram = registry.histogram("x")
    histogram.observe(1)
    with pytest.raises(ValueError):
        histogram.percentile(101)


def test_snapshot_shape_is_json_safe_and_sorted():
    import json

    registry = MetricsRegistry()
    registry.counter("b_count").inc()
    registry.counter("a_count").inc(2)
    registry.gauge("depth").set(3)
    registry.histogram("lat").observe(12.5)
    snapshot = registry.snapshot()
    json.dumps(snapshot)
    assert list(snapshot["counters"]) == ["a_count", "b_count"]
    assert snapshot["histograms"]["lat"]["count"] == 1
