"""Country assembly.

:func:`Country.generate` builds the complete national environment from a seed
and a :class:`WorldSpec`. The world digest is a canonical SHA-256 over every
generated entity; two runs with the same seed must produce identical digests.
The digest is the backbone of the determinism test harness and later of
replay verification.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from dataclasses import dataclass

from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.facilities import Facilities, generate_facilities
from aegisgrid.worldgen.regions import City, Region, generate_regions
from aegisgrid.worldgen.roads import RoadNetwork, generate_roads
from aegisgrid.worldgen.spec import WorldSpec


@dataclass
class Country:
    seed: int
    spec: WorldSpec
    regions: list[Region]
    roads: RoadNetwork
    facilities: Facilities

    @classmethod
    def generate(cls, seed: int, spec: WorldSpec) -> "Country":
        if not isinstance(seed, int):
            raise TypeError("seed must be an int")
        hub = RngHub(seed)
        regions = generate_regions(hub, spec)
        roads = generate_roads(hub, regions)
        facilities = generate_facilities(hub, regions)
        return cls(seed=seed, spec=spec, regions=regions, roads=roads, facilities=facilities)

    # -- lookups -----------------------------------------------------------

    def cities(self) -> list[City]:
        return [c for r in self.regions for c in r.cities]

    def city_by_id(self, city_id: str) -> City:
        for region in self.regions:
            for city in region.cities:
                if city.city_id == city_id:
                    return city
        raise KeyError(f"unknown city: {city_id}")

    def region_by_id(self, region_id: str) -> Region:
        for region in self.regions:
            if region.region_id == region_id:
                return region
        raise KeyError(f"unknown region: {region_id}")

    # -- determinism harness ------------------------------------------------

    def world_digest(self) -> str:
        """Stable SHA-256 fingerprint of the entire generated world."""
        payload = {
            "seed": self.seed,
            "spec": dataclasses.asdict(self.spec),
            "regions": [dataclasses.asdict(r) for r in self.regions],
            "roads": {
                "nodes": {k: list(v) for k, v in sorted(self.roads.nodes.items())},
                "segments": [
                    dataclasses.asdict(self.roads.segments[k]) for k in sorted(self.roads.segments)
                ],
            },
            "facilities": dataclasses.asdict(self.facilities),
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
