import pytest

from aegisgrid.routing.cache import CachingRouter
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment


def grid():
    network = RoadNetwork()
    names = ["a", "b", "c", "d", "e"]
    for i, name in enumerate(names):
        network.add_node(name, float(i * 10), 0.0)
    for left, right in zip(names, names[1:]):
        network.add_segment(RoadSegment(f"r-{left}{right}", left, right, 10.0, "regional"))
    conditions = RoadConditions(network)
    return network, conditions, CachingRouter(Router(network, conditions))


def test_cached_result_equals_computed_result():
    _, _, cached = grid()
    first = cached.shortest_route("a", "e")
    second = cached.shortest_route("a", "e")
    assert first == second
    assert cached.hits == 1
    assert cached.misses == 1


def test_distinct_pairs_are_cached_separately():
    _, _, cached = grid()
    cached.shortest_route("a", "c")
    cached.shortest_route("a", "e")
    cached.shortest_route("b", "d")
    assert len(cached) == 3
    assert cached.misses == 3


def test_lru_eviction_keeps_recent_entries():
    network, conditions, _ = grid()
    cached = CachingRouter(Router(network, conditions), max_entries=2)
    cached.shortest_route("a", "b")
    cached.shortest_route("a", "c")
    cached.shortest_route("a", "b")   # refresh a-b
    cached.shortest_route("a", "d")   # evicts a-c
    assert len(cached) == 2
    cached.shortest_route("a", "c")
    assert cached.misses == 4


def test_invalidate_clears_everything():
    _, _, cached = grid()
    cached.shortest_route("a", "e")
    cached.invalidate()
    assert len(cached) == 0
    cached.shortest_route("a", "e")
    assert cached.misses == 2


def test_invalidate_then_recompute_sees_new_conditions():
    _, conditions, cached = grid()
    before = cached.shortest_route("a", "e").minutes
    conditions.set_congestion("r-ab", 4.0)
    cached.invalidate()
    after = cached.shortest_route("a", "e").minutes
    assert after > before


def test_hit_rate_reporting():
    _, _, cached = grid()
    assert cached.hit_rate == 0.0
    cached.shortest_route("a", "b")
    cached.shortest_route("a", "b")
    cached.shortest_route("a", "b")
    assert cached.hit_rate == pytest.approx(2 / 3)


def test_capacity_must_be_positive():
    network, conditions, _ = grid()
    with pytest.raises(ValueError):
        CachingRouter(Router(network, conditions), max_entries=0)
