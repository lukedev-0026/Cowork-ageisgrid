from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.resources.model import generate_fleet
from aegisgrid.resources.personnel import (
    ROLES_BY_STATION,
    Shift,
    generate_personnel,
    on_duty_count,
    station_readiness,
)
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def build(seed=2025):
    country = Country.generate(seed, DEV)
    roster = generate_personnel(RngHub(seed), country.facilities)
    return country, roster


def test_roster_generation_is_deterministic():
    _, a = build()
    _, b = build()
    assert a == b


def test_headcount_matches_station_capacity():
    country, roster = build(7)
    for station in country.facilities.stations:
        staff = [p for p in roster if p.station_id == station.station_id]
        assert len(staff) == station.personnel_capacity


def test_roles_match_station_service():
    country, roster = build(11)
    stations = {s.station_id: s for s in country.facilities.stations}
    for person in roster:
        assert person.role in ROLES_BY_STATION[stations[person.station_id].kind]


def test_all_three_shifts_are_staffed():
    _, roster = build(13)
    assert {p.shift for p in roster} == {Shift.EARLY, Shift.LATE, Shift.NIGHT}


def test_early_shift_on_duty_at_noon_late_not():
    _, roster = build(17)
    noon = SimClock(start_tick=12 * 60)
    early = next(p for p in roster if p.shift is Shift.EARLY)
    late = next(p for p in roster if p.shift is Shift.LATE)
    assert early.on_duty(noon)
    assert not late.on_duty(noon)


def test_station_readiness_bounded_and_positive_at_midday():
    country, roster = build(19)
    fleet = generate_fleet(RngHub(19), country, country.facilities)
    noon = SimClock(start_tick=12 * 60)
    for station in country.facilities.stations:
        kinds = [r.kind for r in fleet if r.home_station_id == station.station_id]
        readiness = station_readiness(station, kinds, roster, noon)
        assert 0.0 <= readiness <= 1.0
    busiest = country.facilities.stations[0]
    kinds = [r.kind for r in fleet if r.home_station_id == busiest.station_id]
    assert station_readiness(busiest, kinds, roster, noon) > 0.0


def test_on_duty_count_only_counts_own_station():
    country, roster = build(23)
    noon = SimClock(start_tick=12 * 60)
    a, b = country.facilities.stations[0], country.facilities.stations[1]
    total = on_duty_count(roster, a.station_id, noon) + on_duty_count(roster, b.station_id, noon)
    both = [p for p in roster if p.station_id in (a.station_id, b.station_id) and p.on_duty(noon)]
    assert total == len(both)


def test_skill_levels_and_certs_in_range():
    _, roster = build(29)
    assert all(1 <= p.skill_level <= 5 for p in roster)
    assert all(len(p.certifications) <= 2 for p in roster)
