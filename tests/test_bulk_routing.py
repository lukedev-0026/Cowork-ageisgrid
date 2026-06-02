"""Tests for single-pass multi-target routing (PERF-2026-04).

Dispatch ranked N candidates with N separate Dijkstra runs per incident;
times_from answers all candidates in one traversal. Results must be
identical to the per-pair queries, including which targets are unreachable.
"""

import pytest

from aegisgrid.routing.cache import CachingRouter
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router, Unreachable
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment
from aegisgrid.worldgen.spec import DEV


def country_router(seed=2025):
    country = Country.generate(seed, DEV)
    conditions = RoadConditions(country.roads)
    return country, conditions, Router(country.roads, conditions)


def test_bulk_times_match_pairwise_queries():
    country, _, router = country_router()
    cities = sorted(country.roads.nodes)
    origin = cities[0]
    targets = set(cities[1:8])
    bulk = router.times_from(origin, targets)
    for target in targets:
        assert bulk[target] == pytest.approx(router.travel_minutes(origin, target))


def test_origin_in_targets_costs_zero():
    country, _, router = country_router()
    origin = sorted(country.roads.nodes)[0]
    assert router.times_from(origin, {origin}) == {origin: 0.0}


def test_unreachable_targets_are_absent():
    network = RoadNetwork()
    for node in ("a", "b", "island"):
        network.add_node(node, 0.0, 0.0)
    network.add_segment(RoadSegment("r-ab", "a", "b", 10.0, "regional"))
    router = Router(network, RoadConditions(network))
    times = router.times_from("a", {"b", "island"})
    assert "b" in times
    assert "island" not in times
    with pytest.raises(Unreachable):
        router.shortest_route("a", "island")


def test_closures_respected_in_bulk_queries():
    network = RoadNetwork()
    for node in ("a", "b"):
        network.add_node(node, 0.0, 0.0)
    network.add_segment(RoadSegment("r-ab", "a", "b", 10.0, "regional"))
    conditions = RoadConditions(network)
    router = Router(network, conditions)
    assert "b" in router.times_from("a", {"b"})
    conditions.close_road("r-ab")
    assert router.times_from("a", {"b"}) == {}


def test_empty_targets_returns_empty():
    country, _, router = country_router()
    origin = sorted(country.roads.nodes)[0]
    assert router.times_from(origin, set()) == {}


def test_unknown_nodes_rejected():
    country, _, router = country_router()
    origin = sorted(country.roads.nodes)[0]
    with pytest.raises(KeyError):
        router.times_from("missing", {origin})
    with pytest.raises(KeyError):
        router.times_from(origin, {"missing"})


def test_caching_router_bulk_query_sees_fresh_conditions():
    network = RoadNetwork()
    for node in ("a", "b"):
        network.add_node(node, 0.0, 0.0)
    network.add_segment(RoadSegment("r-ab", "a", "b", 80.0, "regional"))
    conditions = RoadConditions(network)
    cached = CachingRouter(Router(network, conditions))
    before = cached.times_from("a", {"b"})["b"]
    conditions.set_congestion("r-ab", 2.0)
    after = cached.times_from("a", {"b"})["b"]
    assert after == pytest.approx(before * 2.0)


def test_dispatch_outcomes_unchanged_by_bulk_ranking():
    from aegisgrid.dispatch.engine import DispatchEngine
    from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
    from aegisgrid.resources.model import Resource

    country, _, router = country_router(7)
    cities = sorted(country.roads.nodes)
    fleet = [
        Resource(
            resource_id=f"RES-{i:03d}",
            kind="ambulance",
            home_station_id="STN-1",
            home_city_id=cities[i],
            region_id="REG-1",
        )
        for i in range(6)
    ]
    incident = Incident(
        incident_id="INC-000001",
        created_tick=10,
        city_id=cities[3],
        region_id="REG-1",
        category=Category.MEDICAL,
        subtype="trauma",
        severity=Severity.HIGH,
    )
    incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 10)

    expected_best = min(
        ((router.travel_minutes(r.current_city_id, cities[3]), r.resource_id) for r in fleet),
    )
    decision = DispatchEngine(fleet, router).dispatch(incident, tick=10)
    assert decision.resource_ids == (expected_best[1],)
    assert decision.eta_minutes == pytest.approx(expected_best[0])
