from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.facilities import STATION_KINDS, generate_facilities
from aegisgrid.worldgen.regions import generate_regions
from aegisgrid.worldgen.spec import DEV, NATIONAL


def build(seed, spec=NATIONAL):
    hub = RngHub(seed)
    regions = generate_regions(hub, spec)
    return regions, generate_facilities(hub, regions)


def test_generation_is_deterministic():
    _, a = build(2025)
    _, b = build(2025)
    assert a.hospitals == b.hospitals
    assert a.stations == b.stations
    assert a.shelters == b.shelters
    assert a.towers == b.towers


def test_every_region_has_hospital_shelter_and_tower():
    regions, facilities = build(3)
    for region in regions:
        assert facilities.hospitals_by_region(region.region_id)
        assert any(s.region_id == region.region_id for s in facilities.shelters)
        assert any(t.region_id == region.region_id for t in facilities.towers)


def test_every_city_has_at_least_one_station():
    regions, facilities = build(5, DEV)
    for region in regions:
        for city in region.cities:
            assert facilities.stations_by_city(city.city_id), city.name


def test_station_kinds_are_valid_and_diverse():
    _, facilities = build(7)
    kinds = {s.kind for s in facilities.stations}
    assert kinds <= set(STATION_KINDS)
    assert {"ambulance", "fire", "police"} <= kinds


def test_capacities_are_positive():
    _, facilities = build(11)
    assert all(h.emergency_beds > 0 and h.icu_beds > 0 for h in facilities.hospitals)
    assert all(s.vehicle_bays > 0 and s.personnel_capacity > 0 for s in facilities.stations)
    assert all(sh.capacity > 0 for sh in facilities.shelters)


def test_all_facility_ids_unique():
    _, facilities = build(13)
    ids = (
        [h.hospital_id for h in facilities.hospitals]
        + [s.station_id for s in facilities.stations]
        + [sh.shelter_id for sh in facilities.shelters]
        + [t.tower_id for t in facilities.towers]
    )
    assert len(ids) == len(set(ids))


def test_facilities_reference_real_cities():
    regions, facilities = build(17)
    city_ids = {c.city_id for r in regions for c in r.cities}
    assert all(h.city_id in city_ids for h in facilities.hospitals)
    assert all(s.city_id in city_ids for s in facilities.stations)


def test_urban_regions_get_more_hospital_capacity():
    regions, facilities = build(19)
    by_pop = sorted(regions, key=lambda r: -r.population)
    biggest, smallest = by_pop[0], by_pop[-1]
    big_beds = sum(h.emergency_beds for h in facilities.hospitals_by_region(biggest.region_id))
    small_beds = sum(h.emergency_beds for h in facilities.hospitals_by_region(smallest.region_id))
    assert big_beds > small_beds
