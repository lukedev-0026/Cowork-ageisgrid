"""Regression tests for INC-2026-01-B: double-counted dispatches on redelivery.

Event delivery is at-least-once; after a worker retry burst the operations
dashboard showed 240% dispatch throughput because the projection counted
every redelivery. Applying the same event twice must be a no-op.
"""

from aegisgrid.events.model import Event
from aegisgrid.projections.state import OperationalProjection


def created(eid="EVT-1", iid="INC-000001"):
    return Event(
        event_id=eid,
        tick=10,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": iid, "severity": 3, "city_id": "CITY-1"},
    )


def assigned(eid="EVT-2", iid="INC-000001", rid="RES-001"):
    return Event(
        event_id=eid,
        tick=11,
        origin="dispatch",
        event_type="resource_assigned",
        payload={"incident_id": iid, "resource_id": rid},
    )


def test_duplicate_creation_counts_once():
    projection = OperationalProjection()
    event = created()
    projection.apply(event)
    projection.apply(event)
    assert projection.counters["incidents_created"] == 1
    assert projection.duplicates_skipped == 1


def test_duplicate_assignment_does_not_duplicate_resources():
    projection = OperationalProjection()
    projection.apply(created())
    event = assigned()
    projection.apply(event)
    projection.apply(event)
    assert projection.incidents["INC-000001"]["assigned_resources"] == ["RES-001"]
    assert projection.counters["dispatches"] == 1


def test_replaying_whole_stream_twice_is_stable():
    events = [created(), assigned()]
    once = OperationalProjection()
    once.apply_all(events)
    twice = OperationalProjection()
    twice.apply_all(events)
    twice.apply_all(events)
    assert once.state_digest() == twice.state_digest()


def test_distinct_events_are_not_confused_with_duplicates():
    projection = OperationalProjection()
    projection.apply(created("EVT-1", "INC-000001"))
    projection.apply(created("EVT-2", "INC-000002"))
    assert projection.counters["incidents_created"] == 2
    assert projection.duplicates_skipped == 0


def test_duplicate_terminal_status_counts_resolution_once():
    projection = OperationalProjection()
    projection.apply(created())
    terminal = Event(
        event_id="EVT-3",
        tick=30,
        origin="incidents",
        event_type="incident_status_changed",
        payload={"incident_id": "INC-000001", "status": "resolved"},
    )
    projection.apply(terminal)
    projection.apply(terminal)
    assert projection.counters["incidents_resolved"] == 1


def test_duplicate_hospital_admission_counts_once():
    projection = OperationalProjection()
    admission = Event(
        event_id="EVT-9",
        tick=4,
        origin="hospital",
        event_type="hospital_admission",
        payload={"hospital_id": "HOSP-1"},
    )
    projection.apply(admission)
    projection.apply(admission)
    assert projection.hospital_occupancy["HOSP-1"] == 1


def test_digest_ignores_duplicate_bookkeeping():
    a = OperationalProjection()
    a.apply(created())
    b = OperationalProjection()
    b.apply(created())
    b.apply(created())  # extra duplicate, skipped
    assert a.state_digest() == b.state_digest()
