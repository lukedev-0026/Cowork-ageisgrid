"""Regression tests for INC-2025-11-D: nation-wide zero readiness at night.

The night shift window (22:00-06:00) wraps midnight, but on_duty used a plain
``start <= minute < end`` comparison which is never true for a wrapped
window. Every station reported zero on-duty staff between 22:00 and 06:00 and
night dispatches failed across all regions for two simulated days before the
readiness dashboard made it obvious.
"""

from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.resources.model import generate_fleet
from aegisgrid.resources.personnel import (
    Personnel,
    Shift,
    generate_personnel,
    station_readiness,
)
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def night_worker():
    return Personnel(
        person_id="PER-night001",
        role="paramedic",
        station_id="STN-1",
        region_id="REG-1",
        shift=Shift.NIGHT,
        skill_level=3,
        certifications=(),
    )


def at(hour, minute=0):
    return SimClock(start_tick=hour * 60 + minute)


def test_night_shift_on_duty_before_midnight():
    assert night_worker().on_duty(at(23))


def test_night_shift_on_duty_after_midnight():
    assert night_worker().on_duty(at(3))


def test_night_shift_boundaries():
    worker = night_worker()
    assert worker.on_duty(at(22, 0))        # shift start is inclusive
    assert worker.on_duty(at(0, 0))         # midnight belongs to the night shift
    assert worker.on_duty(at(5, 59))
    assert not worker.on_duty(at(6, 0))     # hand-over to the early shift
    assert not worker.on_duty(at(21, 59))


def test_day_shifts_unaffected_by_fix():
    early = Personnel("PER-e", "paramedic", "STN-1", "REG-1", Shift.EARLY, 3, ())
    late = Personnel("PER-l", "paramedic", "STN-1", "REG-1", Shift.LATE, 3, ())
    assert early.on_duty(at(6, 0)) and not early.on_duty(at(14, 0))
    assert late.on_duty(at(14, 0)) and not late.on_duty(at(22, 0))


def test_every_minute_of_day_has_exactly_one_shift_on_duty():
    workers = {
        shift: Personnel(f"PER-{shift.value}", "paramedic", "STN-1", "REG-1", shift, 3, ())
        for shift in Shift
    }
    for minute in range(0, 24 * 60, 7):
        clock = SimClock(start_tick=minute)
        on_duty = [s for s, w in workers.items() if w.on_duty(clock)]
        assert len(on_duty) == 1, f"minute {minute}: {on_duty}"


def test_station_readiness_positive_at_3am():
    country = Country.generate(31, DEV)
    roster = generate_personnel(RngHub(31), country.facilities)
    fleet = generate_fleet(RngHub(31), country, country.facilities)
    clock = at(3)
    readiness_values = []
    for station in country.facilities.stations:
        kinds = [r.kind for r in fleet if r.home_station_id == station.station_id]
        readiness_values.append(station_readiness(station, kinds, roster, clock))
    assert max(readiness_values) > 0.0
