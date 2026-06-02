"""World generation sizing.

A :class:`WorldSpec` controls how large a generated country is. Three presets
cover the standard workload tiers: a small spec for unit tests and local
development, a medium spec for integration runs, and the national spec used
for full-scale simulations of Norland (20 provinces, 100 cities, millions of
citizens).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorldSpec:
    name: str
    region_count: int
    city_count: int
    population: int
    map_width_km: float = 1000.0
    map_height_km: float = 800.0

    def __post_init__(self) -> None:
        if self.region_count < 1:
            raise ValueError("world needs at least one region")
        if self.city_count < self.region_count:
            raise ValueError("every region needs at least one city")
        if self.population < self.city_count:
            raise ValueError("population too small for city count")


DEV = WorldSpec(name="dev", region_count=4, city_count=12, population=200_000)
INTEGRATION = WorldSpec(name="integration", region_count=10, city_count=40, population=2_000_000)
NATIONAL = WorldSpec(name="national", region_count=20, city_count=100, population=9_500_000)
