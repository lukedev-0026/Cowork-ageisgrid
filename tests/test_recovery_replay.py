from aegisgrid.events.journal import EventJournal
from aegisgrid.projections.state import OperationalProjection
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.replay import ReplayEngine


def populate(journal, start=0, count=20):
    for i in range(start, start + count):
        journal.append(
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 2, "city_id": "CITY-1"},
        )


def test_snapshot_roundtrip_preserves_digest():
    journal = EventJournal()
    populate(journal)
    projection = OperationalProjection.rebuild(journal)
    restored = OperationalProjection.from_snapshot(projection.to_snapshot())
    assert restored.state_digest() == projection.state_digest()


def test_recover_without_checkpoint_equals_cold_rebuild(tmp_path):
    journal = EventJournal()
    populate(journal)
    engine = ReplayEngine(journal, CheckpointStore(tmp_path))
    recovered, report = engine.recover()
    assert recovered.state_digest() == engine.rebuild_full().state_digest()
    assert report.checkpoint_sequence is None
    assert report.events_replayed == 20


def test_recover_from_checkpoint_replays_only_the_tail(tmp_path):
    journal = EventJournal()
    populate(journal, count=30)
    store = CheckpointStore(tmp_path)

    projection = OperationalProjection.rebuild(journal)
    last_sequence = journal.events()[-1].sequence
    store.save(projection, last_sequence)

    populate(journal, start=100, count=5)
    recovered, report = ReplayEngine(journal, store).recover()
    assert report.checkpoint_sequence == last_sequence
    assert report.events_replayed == 5
    assert recovered.counters["incidents_created"] == 35


def test_recovered_state_matches_never_crashed_state(tmp_path):
    journal = EventJournal()
    populate(journal, count=30)
    store = CheckpointStore(tmp_path)
    store.save(OperationalProjection.rebuild(journal), journal.events()[-1].sequence)
    populate(journal, start=200, count=12)

    engine = ReplayEngine(journal, store)
    assert engine.verify_recovery()


def test_load_latest_picks_highest_sequence(tmp_path):
    store = CheckpointStore(tmp_path)
    journal = EventJournal()
    populate(journal, count=5)
    projection = OperationalProjection.rebuild(journal)
    store.save(projection, 3)
    store.save(projection, 11)
    store.save(projection, 7)
    assert store.load_latest().sequence == 11
    assert store.list_sequences() == [3, 7, 11]


def test_checkpoint_boundary_overlap_is_harmless(tmp_path):
    journal = EventJournal()
    populate(journal, count=10)
    store = CheckpointStore(tmp_path)
    # Checkpoint claims sequence 5, so events 6..10 replay on top of a
    # snapshot that already contains them only if idempotency holds.
    projection = OperationalProjection.rebuild(journal)
    store.save(projection, 5)
    recovered, report = ReplayEngine(journal, store).recover()
    assert report.events_replayed == 5
    assert recovered.counters["incidents_created"] == 10
    assert recovered.duplicates_skipped == 5


def test_empty_journal_recovers_to_empty_state(tmp_path):
    engine = ReplayEngine(EventJournal(), CheckpointStore(tmp_path))
    recovered, report = engine.recover()
    assert report.events_replayed == 0
    assert recovered.state_digest() == OperationalProjection().state_digest()
