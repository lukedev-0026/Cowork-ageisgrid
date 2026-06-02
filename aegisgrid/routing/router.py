"""Shortest-time routing over the national road network.

Dijkstra over effective travel minutes (base time x congestion x weather,
closures excluded). Ties are broken by node id so routes are deterministic
regardless of insertion order or platform.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass

from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.worldgen.roads import RoadNetwork


@dataclass(frozen=True)
class Route:
    origin: str
    destination: str
    minutes: float
    road_ids: tuple[str, ...]


class Unreachable(Exception):
    pass


class Router:
    def __init__(self, network: RoadNetwork, conditions: RoadConditions) -> None:
        self._network = network
        self._conditions = conditions

    @property
    def conditions_version(self) -> int:
        return self._conditions.version

    def shortest_route(self, origin: str, destination: str) -> Route:
        if origin not in self._network.nodes:
            raise KeyError(f"unknown origin: {origin}")
        if destination not in self._network.nodes:
            raise KeyError(f"unknown destination: {destination}")
        if origin == destination:
            return Route(origin, destination, 0.0, ())

        best: dict[str, float] = {origin: 0.0}
        came_from: dict[str, tuple[str, str]] = {}
        # Heap entries carry the node id as a tie-breaker for determinism.
        frontier: list[tuple[float, str]] = [(0.0, origin)]
        settled: set[str] = set()

        while frontier:
            cost, node = heapq.heappop(frontier)
            if node in settled:
                continue
            if node == destination:
                return Route(origin, destination, cost, self._rebuild_path(came_from, destination))
            settled.add(node)
            for neighbour, road_id in self._network.neighbours(node):
                segment = self._network.segments[road_id]
                minutes = self._conditions.travel_minutes(segment)
                if minutes == float("inf"):
                    continue
                candidate = cost + minutes
                if candidate < best.get(neighbour, float("inf")):
                    best[neighbour] = candidate
                    came_from[neighbour] = (node, road_id)
                    heapq.heappush(frontier, (candidate, neighbour))

        raise Unreachable(f"no open route from {origin} to {destination}")

    def travel_minutes(self, origin: str, destination: str) -> float:
        return self.shortest_route(origin, destination).minutes

    def times_from(self, origin: str, targets: set[str]) -> dict[str, float]:
        """Travel minutes from ``origin`` to every reachable target, one pass.

        Dispatch ranked N candidate units with N separate Dijkstra runs per
        incident; at national scale routing dominated the dispatch profile
        (PERF-2026-04). One traversal from the incident city answers all
        candidates, terminating as soon as the last target settles.
        Unreachable targets are simply absent from the result.
        """
        if origin not in self._network.nodes:
            raise KeyError(f"unknown origin: {origin}")
        unknown = [t for t in targets if t not in self._network.nodes]
        if unknown:
            raise KeyError(f"unknown targets: {sorted(unknown)[:3]}")
        remaining = set(targets)
        results: dict[str, float] = {}
        if origin in remaining:
            results[origin] = 0.0
            remaining.discard(origin)
        if not remaining:
            return results

        best: dict[str, float] = {origin: 0.0}
        frontier: list[tuple[float, str]] = [(0.0, origin)]
        settled: set[str] = set()
        while frontier and remaining:
            cost, node = heapq.heappop(frontier)
            if node in settled:
                continue
            settled.add(node)
            if node in remaining:
                results[node] = cost
                remaining.discard(node)
                if not remaining:
                    break
            for neighbour, road_id in self._network.neighbours(node):
                segment = self._network.segments[road_id]
                minutes = self._conditions.travel_minutes(segment)
                if minutes == float("inf"):
                    continue
                candidate = cost + minutes
                if candidate < best.get(neighbour, float("inf")):
                    best[neighbour] = candidate
                    heapq.heappush(frontier, (candidate, neighbour))
        return results

    @staticmethod
    def _rebuild_path(came_from: dict[str, tuple[str, str]], destination: str) -> tuple[str, ...]:
        roads: list[str] = []
        node = destination
        while node in came_from:
            node, road_id = came_from[node]
            roads.append(road_id)
        return tuple(reversed(roads))
