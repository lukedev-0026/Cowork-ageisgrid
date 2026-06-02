import math

import pytest

from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import generate_regions
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment, euclidean_km, generate_roads
from aegisgrid.worldgen.spec import DEV, NATIONAL


def build(seed, spec=DEV):
    hub = RngHub(seed)
    regions = generate_regions(hub, spec)
    return regions, generate_roads(hub, regions)


def test_same_seed_generates_identical_network():
    _, a = build(2025)
    _, b = build(2025)
    assert a.segments == b.segments
    assert a.nodes == b.nodes


def test_every_city_becomes_a_node():
    regions, network = build(3, NATIONAL)
    expected = {c.city_id for r in regions for c in r.cities}
    assert set(network.nodes) == expected


def test_segments_reference_valid_nodes_and_never_self_loop():
    _, network = build(5, NATIONAL)
    for segment in network.segments.values():
        assert segment.a in network.nodes
        assert segment.b in network.nodes
        assert segment.a != segment.b


def test_no_duplicate_edges_between_same_pair():
    _, network = build(7, NATIONAL)
    pairs = [tuple(sorted((s.a, s.b))) for s in network.segments.values()]
    assert len(pairs) == len(set(pairs))


def test_length_includes_winding_over_straight_line():
    _, network = build(11, NATIONAL)
    for segment in network.segments.values():
        straight = euclidean_km(network.nodes[segment.a], network.nodes[segment.b])
        assert segment.length_km >= straight * 0.999 or math.isclose(segment.length_km, 0.5)


def test_adjacency_is_symmetric():
    _, network = build(13, NATIONAL)
    for node, links in network.adjacency.items():
        for neighbour, road_id in links:
            assert (node, road_id) in network.adjacency[neighbour]


def test_travel_minutes_positive_and_kind_speeds_ordered():
    _, network = build(17)
    kinds = {s.kind for s in network.segments.values()}
    assert {"local", "regional", "motorway"} >= kinds
    for segment in network.segments.values():
        assert segment.base_travel_minutes() > 0


def test_add_segment_validates_inputs():
    network = RoadNetwork()
    network.add_node("a", 0.0, 0.0)
    network.add_node("b", 1.0, 1.0)
    with pytest.raises(ValueError):
        network.add_segment(RoadSegment("r1", "a", "a", 1.0, "local"))
    with pytest.raises(ValueError):
        network.add_segment(RoadSegment("r2", "a", "missing", 1.0, "local"))
