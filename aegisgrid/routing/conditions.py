"""Live road conditions.

The generated road network is static; conditions on top of it are not.
Closures remove a segment from routing entirely; congestion and weather
multiply its base travel time. Every mutation bumps a version counter so
downstream consumers (route caches, dashboards) can detect staleness.
"""

from __future__ import annotations

from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment


class RoadConditions:
    def __init__(self, network: RoadNetwork) -> None:
        self._network = network
        self._closed: set[str] = set()
        self._congestion: dict[str, float] = {}
        self._weather: dict[str, float] = {}
        self.version = 0

    def _touch(self) -> None:
        self.version += 1

    # -- mutation ----------------------------------------------------------

    def close_road(self, road_id: str) -> None:
        self._require_known(road_id)
        self._closed.add(road_id)
        self._touch()

    def reopen_road(self, road_id: str) -> None:
        self._require_known(road_id)
        self._closed.discard(road_id)
        self._touch()

    def set_congestion(self, road_id: str, multiplier: float) -> None:
        self._require_known(road_id)
        if multiplier < 1.0:
            raise ValueError("congestion cannot make a road faster than free flow")
        if multiplier == 1.0:
            self._congestion.pop(road_id, None)
        else:
            self._congestion[road_id] = multiplier
        self._touch()

    def set_weather_factor(self, road_id: str, multiplier: float) -> None:
        self._require_known(road_id)
        if multiplier < 1.0:
            raise ValueError("weather factor must be >= 1.0")
        if multiplier == 1.0:
            self._weather.pop(road_id, None)
        else:
            self._weather[road_id] = multiplier
        self._touch()

    # -- queries -----------------------------------------------------------

    def is_closed(self, road_id: str) -> bool:
        return road_id in self._closed

    def travel_minutes(self, segment: RoadSegment) -> float:
        """Effective travel time for a segment under current conditions."""
        if segment.road_id in self._closed:
            return float("inf")
        factor = self._congestion.get(segment.road_id, 1.0) * self._weather.get(
            segment.road_id, 1.0
        )
        return segment.base_travel_minutes() * factor

    def _require_known(self, road_id: str) -> None:
        if road_id not in self._network.segments:
            raise KeyError(f"unknown road: {road_id}")
