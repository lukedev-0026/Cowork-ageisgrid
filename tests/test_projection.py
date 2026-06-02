from aegisgrid.events.journal import EventJournal
from aegisgrid.projections.state import OperationalProjection


def journal_with_basic_flow():
    journal = EventJournal()
    journal.append(
        tick=10,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": "INC-000001", "severity": 4, "city_id": "CITY-1"},
        correlation_id="INC-000001",
    )
    journal.append(
        tick=11,
        origin="dispatch",
        event_type="resource_assigned",
        payload={"incident_id": "INC-000001", "resource_id": "RES-001"},
        correlation_id="INC-000001",
    )
    journal.append(
        tick=40,
        origin="incidents",
        event_type="incident_status_changed",
        payload={"incident_id": "INC-000001", "status": "resolved"},
        correlation_id="INC-000001",
    )
    journal.append(
        tick=41,
        origin="dispatch",
        event_type="resource_state_changed",
        payload={"resource_id": "RES-001", "state": "available"},
    )
    return journal


def test_incident_lifecycle_projects_correctly():
    projection = OperationalProjection.rebuild(journal_with_basic_flow())
    assert projection.active_incidents() == {}
    assert projection.counters["incidents_created"] == 1
    assert projection.counters["incidents_resolved"] == 1
    assert projection.counters["dispatches"] == 1


def test_open_incident_is_active_with_assignment():
    journal = EventJournal()
    journal.append(
        tick=5,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": "INC-000002", "severity": 2, "city_id": "CITY-9"},
    )
    journal.append(
        tick=6,
        origin="dispatch",
        event_type="resource_assigned",
        payload={"incident_id": "INC-000002", "resource_id": "RES-007"},
    )
    projection = OperationalProjection.rebuild(journal)
    active = projection.active_incidents()
    assert active["INC-000002"]["assigned_resources"] == ["RES-007"]
    assert projection.engaged_resources()["RES-007"]["assigned_incident"] == "INC-000002"


def test_resource_release_clears_engagement():
    projection = OperationalProjection.rebuild(journal_with_basic_flow())
    assert projection.engaged_resources() == {}
    assert projection.resources["RES-001"]["state"] == "available"


def test_rebuild_equals_incremental_application():
    journal = journal_with_basic_flow()
    incremental = OperationalProjection()
    for event in journal.events():
        incremental.apply(event)
    rebuilt = OperationalProjection.rebuild(journal)
    assert incremental.state_digest() == rebuilt.state_digest()


def test_hospital_occupancy_tracks_admissions_and_discharges():
    journal = EventJournal()
    for _ in range(3):
        journal.append(
            tick=1, origin="hospital", event_type="hospital_admission",
            payload={"hospital_id": "HOSP-1"},
        )
    journal.append(
        tick=2, origin="hospital", event_type="hospital_discharge",
        payload={"hospital_id": "HOSP-1"},
    )
    projection = OperationalProjection.rebuild(journal)
    assert projection.hospital_occupancy["HOSP-1"] == 2


def test_discharge_never_goes_negative():
    journal = EventJournal()
    journal.append(
        tick=1, origin="hospital", event_type="hospital_discharge",
        payload={"hospital_id": "HOSP-2"},
    )
    projection = OperationalProjection.rebuild(journal)
    assert projection.hospital_occupancy["HOSP-2"] == 0


def test_road_closures_project_and_clear():
    journal = EventJournal()
    journal.append(tick=1, origin="roads", event_type="road_closed", payload={"road_id": "ROAD-1"})
    journal.append(tick=2, origin="roads", event_type="road_closed", payload={"road_id": "ROAD-2"})
    journal.append(
        tick=3, origin="roads", event_type="road_reopened", payload={"road_id": "ROAD-1"}
    )
    projection = OperationalProjection.rebuild(journal)
    assert projection.closed_roads == {"ROAD-2"}


def test_unknown_event_types_are_ignored():
    journal = EventJournal()
    journal.append(tick=1, origin="future", event_type="quantum_entanglement", payload={"x": 1})
    projection = OperationalProjection.rebuild(journal)
    assert projection.state_digest() == OperationalProjection().state_digest()
    assert projection.last_applied_tick == 1
