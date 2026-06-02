"""Regression tests for INC-2025-12-B: stale ETAs after weather updates.

A storm raised travel factors across two regions, but dispatch kept quoting
pre-storm ETAs for six hours because nothing called invalidate() after the
weather update. The cache now watches the conditions version and
self-invalidates; manual invalidation still works but is no longer a
correctness requirement.
"""

import pytest

from aegisgrid.routing.cache import CachingRouter
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment


def build():
    network = RoadNetwork()
    network.add_node("a", 0.0, 0.0)
    network.add_node("b", 100.0, 0.0)
    network.add_node("c", 50.0, 10.0)
    network.add_segment(RoadSegment("r-ab", "a", "b", 100.0, "local"))
    network.add_segment(RoadSegment("r-ac", "a", "c", 55.0, "motorway"))
    network.add_segment(RoadSegment("r-cb", "b", "c", 55.0, "motorway"))
    conditions = RoadConditions(network)
    return conditions, CachingRouter(Router(network, conditions))


def test_weather_update_reflected_without_manual_invalidate():
    conditions, cached = build()
    assert cached.shortest_route("a", "b").minutes == pytest.approx(60.0)
    conditions.set_weather_factor("r-ac", 3.0)
    conditions.set_weather_factor("r-cb", 3.0)
    assert cached.shortest_route("a", "b").minutes == pytest.approx(120.0)
    assert cached.auto_invalidations == 1


def test_closure_reflected_without_manual_invalidate():
    conditions, cached = build()
    fast = cached.shortest_route("a", "b")
    assert fast.road_ids == ("r-ac", "r-cb")
    conditions.close_road("r-ac")
    detour = cached.shortest_route("a", "b")
    assert detour.road_ids == ("r-ab",)


def test_reopening_restores_fast_route():
    conditions, cached = build()
    conditions.close_road("r-ac")
    assert cached.shortest_route("a", "b").road_ids == ("r-ab",)
    conditions.reopen_road("r-ac")
    assert cached.shortest_route("a", "b").road_ids == ("r-ac", "r-cb")


def test_unchanged_conditions_keep_serving_hits():
    _, cached = build()
    for _ in range(5):
        cached.shortest_route("a", "b")
    assert cached.hits == 4
    assert cached.auto_invalidations == 0


def test_no_spurious_invalidation_when_cache_empty():
    conditions, cached = build()
    conditions.set_congestion("r-ab", 2.0)
    cached.shortest_route("a", "b")
    assert cached.auto_invalidations == 0


def test_manual_invalidate_still_supported():
    _, cached = build()
    cached.shortest_route("a", "b")
    cached.invalidate()
    assert len(cached) == 0


def test_only_one_invalidation_for_batched_updates():
    conditions, cached = build()
    cached.shortest_route("a", "b")
    conditions.set_weather_factor("r-ab", 1.5)
    conditions.set_weather_factor("r-ac", 1.5)
    conditions.set_weather_factor("r-cb", 1.5)
    cached.shortest_route("a", "b")
    cached.shortest_route("a", "c")
    assert cached.auto_invalidations == 1
