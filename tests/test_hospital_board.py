import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.hospitals.board import HospitalBoard, OverCapacity
from aegisgrid.incidents.model import Severity
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def build(seed=2025, journal=None):
    country = Country.generate(seed, DEV)
    return country, HospitalBoard(country.facilities, journal=journal)


def first_hospital(country):
    return country.facilities.hospitals[0]


def test_admission_and_discharge_track_occupancy():
    country, board = build()
    hospital = first_hospital(country)
    free_before = board.free_emergency_beds(hospital.hospital_id)
    board.admit(hospital.hospital_id, "INC-1", Severity.MODERATE, tick=10)
    assert board.free_emergency_beds(hospital.hospital_id) == free_before - 1
    board.discharge(hospital.hospital_id, "INC-1", Severity.MODERATE, tick=99)
    assert board.free_emergency_beds(hospital.hospital_id) == free_before


def test_hospital_cannot_exceed_physical_capacity():
    country, board = build()
    hospital = first_hospital(country)
    for i in range(hospital.emergency_beds):
        board.admit(hospital.hospital_id, f"INC-{i}", Severity.LOW, tick=10)
    assert board.free_emergency_beds(hospital.hospital_id) == 0
    with pytest.raises(OverCapacity):
        board.admit(hospital.hospital_id, "INC-overflow", Severity.LOW, tick=11)


def test_critical_patients_require_an_icu_bed():
    country, board = build()
    hospital = first_hospital(country)
    for i in range(hospital.icu_beds):
        board.admit(hospital.hospital_id, f"INC-{i}", Severity.CRITICAL, tick=10)
    assert board.free_icu_beds(hospital.hospital_id) == 0
    assert not board.can_accept(hospital.hospital_id, Severity.CRITICAL)
    if board.free_emergency_beds(hospital.hospital_id) > 0:
        assert board.can_accept(hospital.hospital_id, Severity.MODERATE)
    with pytest.raises(OverCapacity):
        board.admit(hospital.hospital_id, "INC-x", Severity.CATASTROPHIC, tick=11)


def test_admissions_and_discharges_are_journaled():
    journal = EventJournal()
    country, board = build(journal=journal)
    hospital = first_hospital(country)
    board.admit(hospital.hospital_id, "INC-7", Severity.HIGH, tick=5)
    board.discharge(hospital.hospital_id, "INC-7", Severity.HIGH, tick=60)
    types = [e.event_type for e in journal.events()]
    assert types == ["hospital_admission", "hospital_discharge"]
    assert all(e.correlation_id == "INC-7" for e in journal.events())


def test_discharge_from_empty_hospital_rejected():
    country, board = build()
    with pytest.raises(ValueError):
        board.discharge(first_hospital(country).hospital_id, "INC-1", Severity.LOW, tick=1)


def test_nearest_accepting_skips_full_hospitals():
    country, board = build()
    router = Router(country.roads, RoadConditions(country.roads))
    city = country.cities()[0].city_id
    first = board.nearest_accepting(city, Severity.LOW, router)
    assert first is not None
    nearest_id, minutes = first
    assert minutes >= 0.0
    hospital = next(
        h for h in country.facilities.hospitals if h.hospital_id == nearest_id
    )
    for i in range(hospital.emergency_beds):
        board.admit(nearest_id, f"INC-{i}", Severity.LOW, tick=1)
    second = board.nearest_accepting(city, Severity.LOW, router)
    assert second is not None
    assert second[0] != nearest_id


def test_no_accepting_hospital_returns_none():
    country, board = build()
    router = Router(country.roads, RoadConditions(country.roads))
    for hospital in country.facilities.hospitals:
        for i in range(hospital.emergency_beds):
            board.admit(hospital.hospital_id, f"INC-{hospital.hospital_id}-{i}", Severity.LOW, tick=1)
    assert board.nearest_accepting(country.cities()[0].city_id, Severity.LOW, router) is None


def test_unknown_hospital_rejected():
    _, board = build()
    with pytest.raises(KeyError):
        board.free_emergency_beds("HOSP-nope")


def test_occupancy_report_shape():
    country, board = build()
    hospital = first_hospital(country)
    board.admit(hospital.hospital_id, "INC-1", Severity.CRITICAL, tick=1)
    report = board.occupancy_report()
    assert report[hospital.hospital_id]["emergency"].startswith("1/")
    assert report[hospital.hospital_id]["icu"].startswith("1/")
