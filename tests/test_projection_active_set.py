"""Tests for the incremental active-incident set (PERF-2026-04).

Dashboards poll active_incidents() after every applied event; scanning the
full incident map made refresh quadratic in incident count. The active set
is now maintained incrementally and must always equal the brute-force scan.
"""

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.projections.state import TERMINAL_INCIDENT_STATUSES, OperationalProjection


def brute_force_active(projection):
    return {
        iid: data
        for iid, data in projection.incidents.items()
        if data["status"] not in TERMINAL_INCIDENT_STATUSES
    }


def created(iid, eid=None, tick=1):
    return Event(
        event_id=eid or f"EVT-c-{iid}",
        tick=tick,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": iid, "severity": 2, "city_id": "CITY-1"},
    )


def status(iid, value, eid=None, tick=2):
    return Event(
        event_id=eid or f"EVT-s-{iid}-{value}",
        tick=tick,
        origin="incidents",
        event_type="incident_status_changed",
        payload={"incident_id": iid, "status": value},
    )


def test_creation_activates_and_resolution_deactivates():
    projection = OperationalProjection()
    projection.apply(created("INC-1"))
    assert set(projection.active_incidents()) == {"INC-1"}
    projection.apply(status("INC-1", "resolved"))
    assert projection.active_incidents() == {}


def test_non_terminal_status_keeps_incident_active():
    projection = OperationalProjection()
    projection.apply(created("INC-1"))
    for value in ("assigned", "responding", "in_progress", "escalated", "contained"):
        projection.apply(status("INC-1", value, eid=f"EVT-{value}"))
        assert set(projection.active_incidents()) == {"INC-1"}, value


def test_active_set_matches_brute_force_over_long_stream():
    projection = OperationalProjection()
    journal = EventJournal()
    for i in range(200):
        journal.append(
            tick=i, origin="incidents", event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 1, "city_id": "C"},
        )
        if i % 3 == 0:
            journal.append(
                tick=i, origin="incidents", event_type="incident_status_changed",
                payload={"incident_id": f"INC-{i:06d}", "status": "resolved"},
            )
    projection.apply_all(journal.events())
    assert projection.active_incidents() == brute_force_active(projection)
    assert len(projection.active_incidents()) == 200 - 67


def test_duplicate_events_do_not_corrupt_the_set():
    projection = OperationalProjection()
    create = created("INC-1")
    resolve = status("INC-1", "resolved")
    projection.apply(create)
    projection.apply(resolve)
    projection.apply(resolve)
    projection.apply(create)  # duplicate create after resolution
    assert projection.active_incidents() == {}


def test_snapshot_roundtrip_rebuilds_active_set():
    projection = OperationalProjection()
    projection.apply(created("INC-1"))
    projection.apply(created("INC-2"))
    projection.apply(status("INC-2", "closed"))
    restored = OperationalProjection.from_snapshot(projection.to_snapshot())
    assert set(restored.active_incidents()) == {"INC-1"}
    assert restored.active_incidents() == brute_force_active(restored)


def test_state_digest_unchanged_by_active_set_bookkeeping():
    a = OperationalProjection()
    a.apply(created("INC-1"))
    snapshot_digest = a.state_digest()
    a.active_incidents()
    a.active_incidents()
    assert a.state_digest() == snapshot_digest


def test_unknown_incident_status_event_is_harmless():
    projection = OperationalProjection()
    projection.apply(status("INC-ghost", "resolved"))
    assert projection.active_incidents() == {}
