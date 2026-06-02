"""Determinism harness: world generation must be byte-for-byte reproducible.

If any of these fail, replay and snapshot comparison are unsound across the
whole platform. Treat failures here as severity-one.
"""

import pytest

from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV, INTEGRATION, NATIONAL


def test_same_seed_same_digest():
    assert Country.generate(2025, DEV).world_digest() == Country.generate(2025, DEV).world_digest()


def test_digest_stable_across_repeated_generation():
    digests = {Country.generate(404, DEV).world_digest() for _ in range(5)}
    assert len(digests) == 1


def test_different_seeds_different_digests():
    assert Country.generate(1, DEV).world_digest() != Country.generate(2, DEV).world_digest()


def test_different_specs_different_digests():
    assert (
        Country.generate(2025, DEV).world_digest()
        != Country.generate(2025, INTEGRATION).world_digest()
    )


def test_national_world_generates_and_is_self_consistent():
    country = Country.generate(2025, NATIONAL)
    assert len(country.regions) == NATIONAL.region_count
    assert len(country.cities()) == NATIONAL.city_count
    assert country.roads.is_connected()
    assert country.facilities.hospitals


def test_city_and_region_lookup():
    country = Country.generate(7, DEV)
    city = country.cities()[0]
    assert country.city_by_id(city.city_id) == city
    assert country.region_by_id(city.region_id).region_id == city.region_id
    with pytest.raises(KeyError):
        country.city_by_id("CITY-missing")
    with pytest.raises(KeyError):
        country.region_by_id("REG-missing")


def test_seed_type_is_validated():
    with pytest.raises(TypeError):
        Country.generate("2025", DEV)  # type: ignore[arg-type]
