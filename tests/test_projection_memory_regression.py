"""Regression tests for INC-2026-04-A: projection dedup memory growth.

A 30-hour national soak grew the applied-id set to 21M entries (~2 GiB) and
checkpoints ballooned with it. Sequenced events now deduplicate exactly via
per-journal high-water marks (O(journals) memory); only legacy
sequence-less events use a bounded id window.
"""

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.projections.state import LEGACY_ID_WINDOW, OperationalProjection


def sequenced(seq, eid=None, iid=None):
    return Event(
        event_id=eid or f"EVT-{seq:08d}",
        tick=seq,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": iid or f"INC-{seq:06d}", "severity": 1, "city_id": "C"},
        sequence=seq,
    )


def test_dedup_memory_is_constant_for_sequenced_streams():
    projection = OperationalProjection()
    for i in range(1, 50_001):
        projection.apply(sequenced(i))
    assert projection.counters["incidents_created"] == 50_000
    assert len(projection._sequence_high_water) == 1
    assert len(projection._legacy_ids) == 0


def test_sequenced_redelivery_is_still_skipped():
    projection = OperationalProjection()
    event = sequenced(7)
    projection.apply(event)
    projection.apply(event)
    assert projection.counters["incidents_created"] == 1
    assert projection.duplicates_skipped == 1


def test_namespaced_sequences_do_not_collide():
    projection = OperationalProjection()
    projection.apply(sequenced(1, eid="north:EVT-00000001", iid="INC-N"))
    projection.apply(sequenced(1, eid="south:EVT-00000001", iid="INC-S"))
    assert projection.counters["incidents_created"] == 2
    assert projection.duplicates_skipped == 0


def test_legacy_window_is_bounded():
    projection = OperationalProjection()
    for i in range(LEGACY_ID_WINDOW * 2):
        projection.apply(
            Event(
                event_id=f"EVT-legacy-{i}",
                tick=1,
                origin="sim",
                event_type="heartbeat",
                sequence=0,
            )
        )
    assert len(projection._legacy_ids) == LEGACY_ID_WINDOW


def test_legacy_duplicates_within_window_skipped():
    projection = OperationalProjection()
    event = Event(event_id="EVT-legacy", tick=1, origin="sim", event_type="heartbeat", sequence=0)
    projection.apply(event)
    projection.apply(event)
    assert projection.duplicates_skipped == 1


def test_snapshot_stays_small_after_long_stream():
    import json

    projection = OperationalProjection()
    for i in range(1, 5_001):
        projection.apply(sequenced(i, iid="INC-same"))
    snapshot = projection.to_snapshot()
    assert snapshot["sequence_high_water"] == {"": 5_000}
    assert snapshot["legacy_ids"] == []
    assert len(json.dumps(snapshot["sequence_high_water"])) < 100


def test_old_checkpoint_format_still_restores_dedup_state():
    legacy_snapshot = {
        "incidents": {},
        "resources": {},
        "hospital_occupancy": {},
        "closed_roads": [],
        "counters": {"incidents_created": 3, "incidents_resolved": 0, "dispatches": 0},
        "last_applied_tick": 3,
        "applied_ids": ["EVT-00000001", "EVT-00000002", "EVT-00000003", "EVT-custom-x"],
    }
    projection = OperationalProjection.from_snapshot(legacy_snapshot)
    assert projection._sequence_high_water == {"": 3}
    assert list(projection._legacy_ids) == ["EVT-custom-x"]
    projection.apply(sequenced(2))
    assert projection.duplicates_skipped == 1


def test_recovery_boundary_dedup_still_works(tmp_path):
    from aegisgrid.recovery.checkpoint import CheckpointStore
    from aegisgrid.recovery.replay import ReplayEngine

    journal = EventJournal()
    for i in range(10):
        journal.append(
            tick=i, origin="incidents", event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 1, "city_id": "C"},
        )
    store = CheckpointStore(tmp_path)
    engine = ReplayEngine(journal, store)
    store.save(engine.rebuild_full(), 5)  # tail 6..10 overlaps the snapshot
    recovered, report = engine.recover()
    assert report.events_replayed == 5
    assert recovered.counters["incidents_created"] == 10
    assert recovered.duplicates_skipped == 5
