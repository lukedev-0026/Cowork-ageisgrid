import pytest

from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import generate_regions
from aegisgrid.worldgen.spec import DEV, NATIONAL, WorldSpec


def test_same_seed_generates_identical_regions():
    a = generate_regions(RngHub(2025), DEV)
    b = generate_regions(RngHub(2025), DEV)
    assert a == b


def test_different_seeds_generate_different_worlds():
    a = generate_regions(RngHub(1), DEV)
    b = generate_regions(RngHub(2), DEV)
    assert [r.name for r in a] != [r.name for r in b]


def test_region_and_city_counts_match_spec():
    regions = generate_regions(RngHub(7), NATIONAL)
    assert len(regions) == NATIONAL.region_count
    assert sum(len(r.cities) for r in regions) == NATIONAL.city_count


def test_every_region_has_at_least_one_city():
    regions = generate_regions(RngHub(11), NATIONAL)
    assert all(len(r.cities) >= 1 for r in regions)


def test_cities_lie_within_map_bounds():
    regions = generate_regions(RngHub(13), NATIONAL)
    for region in regions:
        for city in region.cities:
            assert 0.0 <= city.x_km <= NATIONAL.map_width_km
            assert 0.0 <= city.y_km <= NATIONAL.map_height_km


def test_ids_and_names_are_unique():
    regions = generate_regions(RngHub(17), NATIONAL)
    region_ids = [r.region_id for r in regions]
    city_ids = [c.city_id for r in regions for c in r.cities]
    names = [r.name for r in regions] + [c.name for r in regions for c in r.cities]
    assert len(set(region_ids)) == len(region_ids)
    assert len(set(city_ids)) == len(city_ids)
    assert len(set(names)) == len(names)


def test_urban_regions_exist_and_carry_heavier_population():
    regions = generate_regions(RngHub(19), NATIONAL)
    urban = [r for r in regions if r.climate == "urban"]
    rural = [r for r in regions if r.climate != "urban"]
    assert urban
    assert max(r.population for r in urban) >= max(r.population for r in rural)


def test_world_spec_validation():
    with pytest.raises(ValueError):
        WorldSpec(name="bad", region_count=0, city_count=5, population=1000)
    with pytest.raises(ValueError):
        WorldSpec(name="bad", region_count=5, city_count=3, population=1000)
