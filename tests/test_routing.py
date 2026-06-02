import pytest

from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Route, Router, Unreachable
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment
from aegisgrid.worldgen.spec import DEV


def triangle():
    """a-b direct (slow local), a-c-b via motorway (fast)."""
    network = RoadNetwork()
    network.add_node("a", 0.0, 0.0)
    network.add_node("b", 100.0, 0.0)
    network.add_node("c", 50.0, 10.0)
    network.add_segment(RoadSegment("r-ab", "a", "b", 100.0, "local"))      # 120 min
    network.add_segment(RoadSegment("r-ac", "a", "c", 55.0, "motorway"))    # 30 min
    network.add_segment(RoadSegment("r-cb", "b", "c", 55.0, "motorway"))    # 30 min
    return network, RoadConditions(network)


def test_picks_faster_multi_hop_over_slow_direct():
    network, conditions = triangle()
    route = Router(network, conditions).shortest_route("a", "b")
    assert route.road_ids == ("r-ac", "r-cb")
    assert route.minutes == pytest.approx(60.0)


def test_closure_forces_detour():
    network, conditions = triangle()
    conditions.close_road("r-ac")
    route = Router(network, conditions).shortest_route("a", "b")
    assert route.road_ids == ("r-ab",)
    assert route.minutes == pytest.approx(120.0)


def test_congestion_changes_route_choice():
    network, conditions = triangle()
    conditions.set_congestion("r-ac", 3.0)  # motorway leg now 90 min
    route = Router(network, conditions).shortest_route("a", "b")
    assert route.road_ids == ("r-ab",)


def test_weather_factor_stacks_with_congestion():
    network, conditions = triangle()
    conditions.set_congestion("r-ab", 1.5)
    conditions.set_weather_factor("r-ab", 2.0)
    segment = network.segments["r-ab"]
    assert conditions.travel_minutes(segment) == pytest.approx(120.0 * 3.0)


def test_unreachable_when_everything_closed():
    network, conditions = triangle()
    for road_id in ("r-ab", "r-ac", "r-cb"):
        conditions.close_road(road_id)
    with pytest.raises(Unreachable):
        Router(network, conditions).shortest_route("a", "b")


def test_zero_route_to_self():
    network, conditions = triangle()
    assert Router(network, conditions).shortest_route("a", "a") == Route("a", "a", 0.0, ())


def test_unknown_nodes_rejected():
    network, conditions = triangle()
    router = Router(network, conditions)
    with pytest.raises(KeyError):
        router.shortest_route("missing", "b")
    with pytest.raises(KeyError):
        router.shortest_route("a", "missing")


def test_routes_on_generated_country_are_deterministic_and_valid():
    country = Country.generate(2025, DEV)
    conditions = RoadConditions(country.roads)
    router = Router(country.roads, conditions)
    cities = sorted(country.roads.nodes)
    origin, destination = cities[0], cities[-1]
    a = router.shortest_route(origin, destination)
    b = router.shortest_route(origin, destination)
    assert a == b
    node = origin
    for road_id in a.road_ids:
        segment = country.roads.segments[road_id]
        assert node in (segment.a, segment.b)
        node = segment.b if node == segment.a else segment.a
    assert node == destination


def test_condition_mutations_bump_version():
    network, conditions = triangle()
    v0 = conditions.version
    conditions.close_road("r-ab")
    conditions.set_congestion("r-ac", 2.0)
    conditions.reopen_road("r-ab")
    assert conditions.version == v0 + 3
    with pytest.raises(ValueError):
        conditions.set_congestion("r-ac", 0.5)
    with pytest.raises(KeyError):
        conditions.close_road("r-missing")
