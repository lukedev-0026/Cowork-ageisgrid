"""Road network generation.

The transportation network is an undirected graph whose nodes are cities and
whose edges are road segments. Each city is linked to its nearest neighbours,
and the largest city of each region is promoted to a regional capital joined
to other capitals by motorway. Segment length includes a winding factor over
straight-line distance, and travel speed depends on road class.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import City, Region

SPEED_BY_KIND = {"motorway": 110.0, "regional": 80.0, "local": 50.0}
NEIGHBOUR_LINKS = 2


@dataclass(frozen=True)
class RoadSegment:
    road_id: str
    a: str
    b: str
    length_km: float
    kind: str

    @property
    def speed_kmh(self) -> float:
        return SPEED_BY_KIND[self.kind]

    def base_travel_minutes(self) -> float:
        return self.length_km / self.speed_kmh * 60.0


@dataclass
class RoadNetwork:
    nodes: dict[str, tuple[float, float]] = field(default_factory=dict)
    segments: dict[str, RoadSegment] = field(default_factory=dict)
    adjacency: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

    def add_node(self, node_id: str, x_km: float, y_km: float) -> None:
        self.nodes[node_id] = (x_km, y_km)
        self.adjacency.setdefault(node_id, [])

    def add_segment(self, segment: RoadSegment) -> None:
        if segment.a == segment.b:
            raise ValueError("road segment cannot loop onto its own node")
        if segment.a not in self.nodes or segment.b not in self.nodes:
            raise ValueError("road segment references unknown node")
        self.segments[segment.road_id] = segment
        self.adjacency[segment.a].append((segment.b, segment.road_id))
        self.adjacency[segment.b].append((segment.a, segment.road_id))

    def has_edge(self, a: str, b: str) -> bool:
        return any(nb == b for nb, _ in self.adjacency.get(a, ()))

    def neighbours(self, node_id: str) -> list[tuple[str, str]]:
        return self.adjacency.get(node_id, [])

    def connected_components(self) -> list[set[str]]:
        """Connected components in deterministic (sorted-seed) order."""
        seen: set[str] = set()
        components: list[set[str]] = []
        for start in sorted(self.nodes):
            if start in seen:
                continue
            component = {start}
            frontier = [start]
            while frontier:
                node = frontier.pop()
                for neighbour, _ in self.adjacency[node]:
                    if neighbour not in component:
                        component.add(neighbour)
                        frontier.append(neighbour)
            seen |= component
            components.append(component)
        return components

    def is_connected(self) -> bool:
        return len(self.nodes) == 0 or len(self.connected_components()) == 1


def euclidean_km(p: tuple[float, float], q: tuple[float, float]) -> float:
    return math.hypot(p[0] - q[0], p[1] - q[1])


def generate_roads(hub: RngHub, regions: list[Region]) -> RoadNetwork:
    """Build the national road network over the generated cities."""
    rng = hub.stream("worldgen.roads")
    network = RoadNetwork()
    cities: list[City] = [c for region in regions for c in region.cities]
    for city in cities:
        network.add_node(city.city_id, city.x_km, city.y_km)

    # Local links: each city connects to its nearest neighbours.
    for city in cities:
        ranked = sorted(
            (other for other in cities if other.city_id != city.city_id),
            key=lambda o: (euclidean_km((city.x_km, city.y_km), (o.x_km, o.y_km)), o.city_id),
        )
        for other in ranked[:NEIGHBOUR_LINKS]:
            _link(network, rng, city, other, kind="local")

    # Motorway backbone between regional capitals, in a population-ordered chain.
    capitals = [max(r.cities, key=lambda c: (c.population, c.city_id)) for r in regions]
    capitals.sort(key=lambda c: (-c.population, c.city_id))
    for left, right in zip(capitals, capitals[1:]):
        _link(network, rng, left, right, kind="motorway")

    # Regional connectors: capitals reach their own region's cities directly.
    for region in regions:
        capital = max(region.cities, key=lambda c: (c.population, c.city_id))
        for city in region.cities:
            if city.city_id != capital.city_id and not network.has_edge(capital.city_id, city.city_id):
                _link(network, rng, capital, city, kind="regional")

    _bridge_components(network, rng, cities)
    if not network.is_connected():
        raise AssertionError("road generation must yield a single connected network")
    return network


def _bridge_components(network: RoadNetwork, rng, cities: list[City]) -> None:
    """Join any remaining disconnected components with regional roads.

    Nearest-neighbour and capital links do not guarantee a single component:
    a cluster of remote cities can resolve all of its neighbour links
    internally. Repeatedly bridge the closest pair of cities across the two
    largest components until one remains.
    """
    by_id = {c.city_id: c for c in cities}
    while True:
        components = network.connected_components()
        if len(components) <= 1:
            return
        main = max(components, key=lambda comp: (len(comp), min(comp)))
        best: tuple[float, str, str] | None = None
        for component in components:
            if component is main:
                continue
            for node in sorted(component):
                for other in sorted(main):
                    distance = euclidean_km(network.nodes[node], network.nodes[other])
                    if best is None or (distance, node, other) < best:
                        best = (distance, node, other)
        assert best is not None
        _link(network, rng, by_id[best[1]], by_id[best[2]], kind="regional")


def _link(network: RoadNetwork, rng, a: City, b: City, kind: str) -> None:
    if network.has_edge(a.city_id, b.city_id):
        return
    straight = euclidean_km((a.x_km, a.y_km), (b.x_km, b.y_km))
    winding = rng.uniform(1.15, 1.4)
    length = round(max(straight * winding, 0.5), 3)
    first, second = sorted((a.city_id, b.city_id))
    network.add_segment(
        RoadSegment(
            road_id=entity_id("ROAD", first, second),
            a=first,
            b=second,
            length_km=length,
            kind=kind,
        )
    )
