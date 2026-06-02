"""Regression tests for INC-2025-12-C: event id collisions in same-tick bursts.

During a storm burst, two trauma incidents created in the same simulated
minute produced events with identical content-derived ids; downstream
deduplication silently dropped one and an ambulance was never dispatched.
The journal now owns identity through a monotonic sequence.
"""

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event


def test_same_shaped_events_in_same_tick_get_distinct_ids():
    journal = EventJournal()
    a = journal.append(tick=7, origin="incidents", event_type="incident_created")
    b = journal.append(tick=7, origin="incidents", event_type="incident_created")
    assert a.event_id != b.event_id
    assert len(journal.verify_integrity()) == 0


def test_sequences_are_strictly_increasing():
    journal = EventJournal()
    events = [journal.append(tick=1, origin="sim", event_type="heartbeat") for _ in range(10)]
    sequences = [e.sequence for e in events]
    assert sequences == list(range(1, 11))


def test_reopened_journal_continues_sequence(tmp_path):
    path = tmp_path / "journal.jsonl"
    journal = EventJournal(path)
    journal.append(tick=1, origin="sim", event_type="heartbeat")
    journal.append(tick=2, origin="sim", event_type="heartbeat")

    reopened = EventJournal(path)
    event = reopened.append(tick=3, origin="sim", event_type="heartbeat")
    assert event.sequence == 3
    assert event.event_id == "EVT-00000003"
    assert reopened.verify_integrity() == []


def test_identical_append_orders_produce_identical_ids():
    def run():
        journal = EventJournal()
        journal.append(tick=1, origin="a", event_type="x")
        journal.append(tick=1, origin="b", event_type="y", payload={"k": 1})
        return [e.event_id for e in journal.events()]

    assert run() == run()


def test_legacy_events_without_sequence_are_tolerated(tmp_path):
    path = tmp_path / "journal.jsonl"
    legacy = Event(event_id="EVT-legacy-1", tick=1, origin="sim", event_type="x")
    path.write_text(legacy.to_record() + "\n", encoding="utf-8")
    journal = EventJournal(path)
    fresh = journal.append(tick=2, origin="sim", event_type="y")
    assert fresh.sequence == 1
    assert journal.verify_integrity() == []


def test_integrity_flags_duplicate_sequences(tmp_path):
    path = tmp_path / "journal.jsonl"
    first = Event(event_id="EVT-a", tick=1, origin="sim", event_type="x", sequence=5)
    second = Event(event_id="EVT-b", tick=2, origin="sim", event_type="x", sequence=5)
    path.write_text(first.to_record() + "\n" + second.to_record() + "\n", encoding="utf-8")
    problems = EventJournal(path).verify_integrity()
    assert any("sequence not increasing" in p for p in problems)
