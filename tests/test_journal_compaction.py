import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.compaction import (
    COMPACTION_MARKER_TYPE,
    CompactionError,
    compact,
    verify_no_event_lost,
)
from aegisgrid.recovery.replay import ReplayEngine


def build_journal(path, count=20):
    journal = EventJournal(path)
    for i in range(count):
        journal.append(
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 1, "city_id": "C"},
        )
    return journal


def checkpointed(tmp_path, count=20, at_sequence=12):
    journal_path = tmp_path / "journal.jsonl"
    journal = build_journal(journal_path, count)
    store = CheckpointStore(tmp_path / "checkpoints")
    engine = ReplayEngine(journal, store)
    store.save(engine.rebuild_full(), at_sequence)
    return journal_path, store


def test_compaction_archives_covered_prefix(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    report = compact(journal_path, store)
    assert report["archived"] == 12
    assert report["remaining"] == 8
    assert verify_no_event_lost(journal_path, report)


def test_recovery_state_identical_after_compaction(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    before, _ = ReplayEngine(EventJournal(journal_path), store).recover()
    compact(journal_path, store)
    after, report = ReplayEngine(EventJournal(journal_path), store).recover()
    assert after.state_digest() == before.state_digest()
    assert report.events_replayed == 8


def test_compaction_requires_a_healthy_checkpoint(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    build_journal(journal_path)
    empty_store = CheckpointStore(tmp_path / "checkpoints")
    with pytest.raises(CompactionError):
        compact(journal_path, empty_store)


def test_corrupt_checkpoint_does_not_authorize_compaction(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    for sequence in store.list_sequences():
        (store._dir / f"checkpoint-{sequence:010d}.json").write_text("junk", encoding="utf-8")
    with pytest.raises(CompactionError):
        compact(journal_path, store)


def test_second_compaction_is_a_no_op(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    compact(journal_path, store)
    report = compact(journal_path, store)
    assert report == {"archived": 0, "remaining": 8, "archive": None}


def test_sequences_continue_after_compaction(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    compact(journal_path, store)
    journal = EventJournal(journal_path)
    event = journal.append(tick=99, origin="incidents", event_type="incident_created",
                           payload={"incident_id": "INC-new", "severity": 1, "city_id": "C"})
    assert event.sequence == 21


def test_sequences_continue_even_with_empty_tail(tmp_path):
    journal_path, store = checkpointed(tmp_path, count=10, at_sequence=10)
    compact(journal_path, store)
    journal = EventJournal(journal_path)
    event = journal.append(tick=99, origin="sim", event_type="heartbeat")
    assert event.sequence == 11


def test_marker_is_invisible_to_projections(tmp_path):
    journal_path, store = checkpointed(tmp_path)
    compact(journal_path, store)
    journal = EventJournal(journal_path)
    marker = journal.events()[0]
    assert marker.event_type == COMPACTION_MARKER_TYPE
    from aegisgrid.projections.state import OperationalProjection

    projection = OperationalProjection()
    projection.apply(marker)
    assert projection.state_digest() == OperationalProjection().state_digest()
