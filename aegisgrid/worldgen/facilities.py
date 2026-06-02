"""Facility generation: hospitals, emergency stations, shelters, comm towers.

Facility density scales with population. Every region is guaranteed a
hospital, a shelter and a communication tower; every city is guaranteed at
least one emergency station so dispatch always has a local origin point.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import Region

STATION_KINDS = ("ambulance", "fire", "police", "rescue")
SPECIALTIES = ("trauma", "cardiac", "burns", "neuro", "paediatric", "toxicology")

POP_PER_HOSPITAL = 90_000
POP_PER_STATION = 25_000


@dataclass(frozen=True)
class Hospital:
    hospital_id: str
    name: str
    city_id: str
    region_id: str
    emergency_beds: int
    icu_beds: int
    surgical_suites: int
    specialties: tuple[str, ...]


@dataclass(frozen=True)
class EmergencyStation:
    station_id: str
    city_id: str
    region_id: str
    kind: str
    vehicle_bays: int
    personnel_capacity: int


@dataclass(frozen=True)
class Shelter:
    shelter_id: str
    city_id: str
    region_id: str
    capacity: int
    supply_days: int


@dataclass(frozen=True)
class CommTower:
    tower_id: str
    region_id: str
    x_km: float
    y_km: float
    range_km: float


@dataclass
class Facilities:
    hospitals: list[Hospital] = field(default_factory=list)
    stations: list[EmergencyStation] = field(default_factory=list)
    shelters: list[Shelter] = field(default_factory=list)
    towers: list[CommTower] = field(default_factory=list)

    def hospitals_by_region(self, region_id: str) -> list[Hospital]:
        return [h for h in self.hospitals if h.region_id == region_id]

    def stations_by_city(self, city_id: str) -> list[EmergencyStation]:
        return [s for s in self.stations if s.city_id == city_id]


def generate_facilities(hub: RngHub, regions: list[Region]) -> Facilities:
    rng = hub.stream("worldgen.facilities")
    facilities = Facilities()

    for region in regions:
        cities = sorted(region.cities, key=lambda c: (-c.population, c.city_id))

        hospital_count = max(1, region.population // POP_PER_HOSPITAL)
        for i in range(hospital_count):
            city = cities[i % len(cities)]
            scale = 1.5 if region.climate == "urban" else 1.0
            facilities.hospitals.append(
                Hospital(
                    hospital_id=entity_id("HOSP", region.region_id, i),
                    name=f"{city.name} General {i + 1}",
                    city_id=city.city_id,
                    region_id=region.region_id,
                    emergency_beds=int(rng.randint(12, 40) * scale),
                    icu_beds=int(rng.randint(4, 12) * scale),
                    surgical_suites=rng.randint(2, 6),
                    specialties=tuple(sorted(rng.sample(SPECIALTIES, k=rng.randint(2, 4)))),
                )
            )

        station_budget = max(len(cities), region.population // POP_PER_STATION)
        kind_cycle = 0
        for i in range(station_budget):
            city = cities[i % len(cities)]
            kind = STATION_KINDS[kind_cycle % len(STATION_KINDS)]
            kind_cycle += 1
            facilities.stations.append(
                EmergencyStation(
                    station_id=entity_id("STN", region.region_id, kind, i),
                    city_id=city.city_id,
                    region_id=region.region_id,
                    kind=kind,
                    vehicle_bays=rng.randint(2, 8),
                    personnel_capacity=rng.randint(10, 40),
                )
            )

        shelter_count = max(1, region.population // 250_000)
        for i in range(shelter_count):
            city = cities[i % len(cities)]
            facilities.shelters.append(
                Shelter(
                    shelter_id=entity_id("SHLT", region.region_id, i),
                    city_id=city.city_id,
                    region_id=region.region_id,
                    capacity=rng.randint(200, 2_000),
                    supply_days=rng.randint(3, 14),
                )
            )

        tower_count = max(1, len(cities) // 3)
        for i in range(tower_count):
            facilities.towers.append(
                CommTower(
                    tower_id=entity_id("TWR", region.region_id, i),
                    region_id=region.region_id,
                    x_km=round(region.center_x_km + rng.uniform(-30.0, 30.0), 3),
                    y_km=round(region.center_y_km + rng.uniform(-30.0, 30.0), 3),
                    range_km=round(rng.uniform(40.0, 90.0), 1),
                )
            )

    # Guarantee every city hosts at least one station of any kind.
    covered = {s.city_id for s in facilities.stations}
    for region in regions:
        for city in region.cities:
            if city.city_id not in covered:
                facilities.stations.append(
                    EmergencyStation(
                        station_id=entity_id("STN", region.region_id, "fill", city.city_id),
                        city_id=city.city_id,
                        region_id=region.region_id,
                        kind="ambulance",
                        vehicle_bays=2,
                        personnel_capacity=10,
                    )
                )
    return facilities
