"""Regression tests for INC-2025-10-A: disconnected road networks.

Dispatch planning assumes any station can reach any city. Several dev-tier
seeds produced road graphs where remote city clusters satisfied all their
nearest-neighbour links internally and were unreachable from the rest of the
country. Generation now bridges components and asserts connectivity.
"""

from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import generate_regions
from aegisgrid.worldgen.roads import RoadNetwork, generate_roads
from aegisgrid.worldgen.spec import DEV, INTEGRATION, NATIONAL


def build(seed, spec):
    hub = RngHub(seed)
    regions = generate_regions(hub, spec)
    return generate_roads(hub, regions)


def test_dev_worlds_connected_across_many_seeds():
    for seed in range(40):
        assert build(seed, DEV).is_connected(), f"seed {seed} disconnected"


def test_integration_world_connected():
    assert build(2025, INTEGRATION).is_connected()


def test_national_world_connected():
    assert build(2025, NATIONAL).is_connected()


def test_single_component_reported_for_connected_graph():
    network = build(3, DEV)
    components = network.connected_components()
    assert len(components) == 1
    assert components[0] == set(network.nodes)


def test_components_detected_on_manually_split_graph():
    network = RoadNetwork()
    for node in ("a", "b", "c", "d"):
        network.add_node(node, 0.0, 0.0)
    from aegisgrid.worldgen.roads import RoadSegment

    network.add_segment(RoadSegment("r1", "a", "b", 1.0, "local"))
    network.add_segment(RoadSegment("r2", "c", "d", 1.0, "local"))
    assert not network.is_connected()
    assert len(network.connected_components()) == 2


def test_empty_network_counts_as_connected():
    assert RoadNetwork().is_connected()


def test_bridging_remains_deterministic():
    a = build(21, DEV)
    b = build(21, DEV)
    assert a.segments == b.segments
