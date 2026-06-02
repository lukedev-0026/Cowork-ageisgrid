"""Regression tests for INC-2026-05-A: recovery resurrected resolved incidents.

During the May recovery drill a lagging regional journal redelivered create
and status events with fresh event ids after incidents had already resolved.
Dedup can't catch a fresh id, so 312 resolved incidents reopened on the
national dashboard. Terminal incidents are tombstones now: late creates and
late non-terminal status changes are counted and ignored.
"""

from aegisgrid.events.model import Event
from aegisgrid.projections.state import OperationalProjection


def create(iid, eid):
    return Event(
        event_id=eid,
        tick=10,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": iid, "severity": 3, "city_id": "CITY-1"},
    )


def set_status(iid, status, eid, tick=20):
    return Event(
        event_id=eid,
        tick=tick,
        origin="incidents",
        event_type="incident_status_changed",
        payload={"incident_id": iid, "status": status},
    )


def resolved_projection(iid="INC-1"):
    projection = OperationalProjection()
    projection.apply(create(iid, "EVT-1"))
    projection.apply(set_status(iid, "resolved", "EVT-2"))
    return projection


def test_late_create_with_fresh_id_does_not_resurrect():
    projection = resolved_projection()
    projection.apply(create("INC-1", "EVT-99"))
    assert projection.active_incidents() == {}
    assert projection.incidents["INC-1"]["status"] == "resolved"
    assert projection.counters["resurrections_blocked"] == 1
    assert projection.counters["incidents_created"] == 1


def test_late_non_terminal_status_does_not_resurrect():
    projection = resolved_projection()
    projection.apply(set_status("INC-1", "in_progress", "EVT-98", tick=30))
    assert projection.active_incidents() == {}
    assert projection.counters["resurrections_blocked"] == 1


def test_terminal_to_terminal_transition_still_allowed():
    projection = resolved_projection()
    projection.apply(set_status("INC-1", "closed", "EVT-97", tick=40))
    assert projection.incidents["INC-1"]["status"] == "closed"
    assert projection.counters["resurrections_blocked"] == 0


def test_legitimate_lifecycle_before_resolution_unaffected():
    projection = OperationalProjection()
    projection.apply(create("INC-2", "EVT-1"))
    for i, status in enumerate(("assigned", "escalated", "in_progress", "contained")):
        projection.apply(set_status("INC-2", status, f"EVT-s{i}", tick=11 + i))
        assert set(projection.active_incidents()) == {"INC-2"}
    projection.apply(set_status("INC-2", "resolved", "EVT-end", tick=50))
    assert projection.counters["resurrections_blocked"] == 0


def test_tombstone_protection_survives_snapshot_roundtrip():
    projection = resolved_projection()
    restored = OperationalProjection.from_snapshot(projection.to_snapshot())
    restored.apply(create("INC-1", "EVT-99"))
    assert restored.active_incidents() == {}
    assert restored.counters["resurrections_blocked"] == 1


def test_old_snapshots_without_the_counter_still_load():
    projection = resolved_projection()
    snapshot = projection.to_snapshot()
    del snapshot["counters"]["resurrections_blocked"]
    restored = OperationalProjection.from_snapshot(snapshot)
    restored.apply(create("INC-1", "EVT-99"))
    assert restored.counters["resurrections_blocked"] == 1


def test_drill_scenario_replay_is_clean():
    """The drill's redelivery pattern: resolve, then a burst of late events."""
    projection = resolved_projection()
    for i in range(20):
        projection.apply(create("INC-1", f"EVT-late-{i}"))
        projection.apply(set_status("INC-1", "assigned", f"EVT-latest-{i}", tick=60 + i))
    assert projection.active_incidents() == {}
    assert projection.counters["resurrections_blocked"] == 40
    assert projection.counters["incidents_created"] == 1
