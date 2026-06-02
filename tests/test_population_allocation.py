"""Regression tests: city populations must sum exactly to regional totals.

Naive per-city rounding let totals drift by thousands of citizens per region,
skewing facility density and (downstream) incident rate calculations.
"""

import pytest

from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.regions import allocate_exactly, generate_regions
from aegisgrid.worldgen.spec import DEV, NATIONAL


def test_city_populations_sum_to_region_population():
    for seed in (1, 2, 3, 2025, 9999):
        for region in generate_regions(RngHub(seed), NATIONAL):
            assert sum(c.population for c in region.cities) == region.population


def test_city_populations_sum_for_dev_spec():
    for seed in range(20):
        for region in generate_regions(RngHub(seed), DEV):
            assert sum(c.population for c in region.cities) == region.population


def test_no_negative_city_population():
    for region in generate_regions(RngHub(2025), NATIONAL):
        assert all(c.population >= 0 for c in region.cities)


def test_allocate_exactly_sums_to_total():
    shares = allocate_exactly(1000, [0.3, 0.3, 0.4])
    assert sum(shares) == 1000


def test_allocate_exactly_handles_awkward_remainders():
    shares = allocate_exactly(100, [1.0, 1.0, 1.0])
    assert sum(shares) == 100
    assert sorted(shares) in ([33, 33, 34], [33, 34, 33])


def test_allocate_exactly_zero_total_and_zero_weights():
    assert allocate_exactly(0, [1.0, 2.0]) == [0, 0]
    assert sum(allocate_exactly(10, [0.0, 0.0])) == 10


def test_allocate_exactly_rejects_bad_inputs():
    with pytest.raises(ValueError):
        allocate_exactly(-1, [1.0])
    with pytest.raises(ValueError):
        allocate_exactly(10, [])
    with pytest.raises(ValueError):
        allocate_exactly(10, [1.0, -2.0])


def test_allocation_is_deterministic():
    a = allocate_exactly(987, [0.1, 0.25, 0.4, 0.25])
    b = allocate_exactly(987, [0.1, 0.25, 0.4, 0.25])
    assert a == b
