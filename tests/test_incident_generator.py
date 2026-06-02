from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.incidents.generator import IncidentGenerator, poisson_draw
from aegisgrid.incidents.model import Category, IncidentStatus, Severity
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def make_generator(seed=2025):
    country = Country.generate(seed, DEV)
    return IncidentGenerator(country, RngHub(seed))


def test_generation_is_deterministic_for_same_seed():
    a = make_generator().generate_window(SimClock(), 240)
    b = make_generator().generate_window(SimClock(), 240)
    assert [i.incident_id for i in a] == [i.incident_id for i in b]
    assert [(i.city_id, i.category, i.severity) for i in a] == [
        (i.city_id, i.category, i.severity) for i in b
    ]


def test_incident_ids_are_unique_and_sequential():
    incidents = make_generator().generate_window(SimClock(), 240)
    ids = [i.incident_id for i in incidents]
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)


def test_generated_incidents_await_assignment():
    incidents = make_generator().generate_window(SimClock(), 240)
    assert incidents
    assert all(i.status is IncidentStatus.AWAITING_ASSIGNMENT for i in incidents)


def test_severity_distribution_is_heavy_tailed():
    incidents = make_generator(7).generate_window(SimClock(), 24 * 60 * 3)
    low = sum(1 for i in incidents if i.severity is Severity.LOW)
    catastrophic = sum(1 for i in incidents if i.severity is Severity.CATASTROPHIC)
    assert low > catastrophic * 5
    assert catastrophic >= 0


def test_bigger_cities_generate_more_incidents():
    country = Country.generate(11, DEV)
    generator = IncidentGenerator(country, RngHub(11))
    incidents = generator.generate_window(SimClock(), 24 * 60 * 3)
    by_city: dict[str, int] = {}
    for incident in incidents:
        by_city[incident.city_id] = by_city.get(incident.city_id, 0) + 1
    cities = sorted(country.cities(), key=lambda c: -c.population)
    biggest, smallest = cities[0], cities[-1]
    assert by_city.get(biggest.city_id, 0) >= by_city.get(smallest.city_id, 0)


def test_rush_hour_boosts_public_safety_weight():
    generator = make_generator()
    rush = generator.category_weights(SimClock(start_tick=8 * 60))
    midday = generator.category_weights(SimClock(start_tick=13 * 60))
    assert rush[Category.PUBLIC_SAFETY] > midday[Category.PUBLIC_SAFETY]


def test_night_reduces_overall_activity():
    generator = make_generator()
    night = generator.category_weights(SimClock(start_tick=2 * 60))
    midday = generator.category_weights(SimClock(start_tick=13 * 60))
    assert night[Category.PUBLIC_SAFETY] < midday[Category.PUBLIC_SAFETY]
    assert night[Category.MEDICAL] > midday[Category.MEDICAL]


def test_poisson_draw_edge_cases():
    rng = RngHub(1).stream("t")
    assert poisson_draw(rng, 0.0) == 0
    assert poisson_draw(rng, -1.0) == 0
    samples = [poisson_draw(rng, 2.0) for _ in range(2000)]
    mean = sum(samples) / len(samples)
    assert 1.8 < mean < 2.2
