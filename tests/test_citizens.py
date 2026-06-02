from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.incidents.generator import IncidentGenerator
from aegisgrid.worldgen.citizens import (
    AGE_BANDS,
    RISK_LEVELS,
    ActivityModel,
    generate_cohorts,
)
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def build(seed=2025):
    country = Country.generate(seed, DEV)
    cohorts = generate_cohorts(RngHub(seed), country)
    return country, cohorts, ActivityModel(country, cohorts)


def test_cohort_generation_is_deterministic():
    _, a, _ = build()
    _, b, _ = build()
    assert a == b


def test_cohort_sizes_sum_to_city_population():
    country, cohorts, _ = build(7)
    for city in country.cities():
        total = sum(c.size for c in cohorts if c.city_id == city.city_id)
        assert total == city.population


def test_cohort_dimensions_are_valid():
    _, cohorts, _ = build(11)
    assert all(c.age_band in AGE_BANDS for c in cohorts)
    assert all(c.risk_level in RISK_LEVELS for c in cohorts)
    assert all(c.size >= 0 for c in cohorts)


def test_seniors_skew_vulnerable():
    _, cohorts, _ = build(13)
    def share(age_band):
        total = sum(c.size for c in cohorts if c.age_band == age_band)
        vulnerable = sum(
            c.size for c in cohorts if c.age_band == age_band and c.risk_level == "vulnerable"
        )
        return vulnerable / max(total, 1)
    assert share("senior") > share("adult")


def test_national_population_is_conserved_around_the_clock():
    country, _, activity = build(17)
    national = sum(c.population for c in country.cities())
    assert activity.total_population(SimClock(start_tick=3 * 60)) == national
    assert activity.total_population(SimClock(start_tick=11 * 60)) == national


def test_commuters_flow_to_regional_capitals_during_work_hours():
    country, _, activity = build(19)
    region = max(country.regions, key=lambda r: len(r.cities))
    capital = max(region.cities, key=lambda c: (c.population, c.city_id))
    night = activity.effective_population(capital.city_id, SimClock(start_tick=2 * 60))
    workday = activity.effective_population(capital.city_id, SimClock(start_tick=11 * 60))
    if len(region.cities) > 1:
        assert workday > night
    else:
        assert workday == night


def test_incident_generator_accepts_activity_model():
    country, _, activity = build(23)
    generator = IncidentGenerator(country, RngHub(23), activity=activity)
    incidents = generator.generate_window(SimClock(start_tick=10 * 60), 120)
    assert all(i.incident_id.startswith("INC-") for i in incidents)
