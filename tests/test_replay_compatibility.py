"""Regression tests for INC-2026-03-B: recovery from pre-v2 journals.

A node recovering from a January (v1) journal crashed because replay handed
the projection payloads without v2 fields. Replay now routes every event
through the canonical migration chain, so journals of any historical version
recover to the same state as their modern equivalents.
"""

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.replay import ReplayEngine


def write_v1_journal(path, count=10):
    lines = []
    for i in range(1, count + 1):
        lines.append(
            Event(
                event_id=f"EVT-{i:08d}",
                tick=i,
                origin="incidents",
                event_type="incident_created",
                payload={"incident_id": f"INC-{i:06d}", "severity": 2, "city_id": "CITY-1"},
                version=1,
                sequence=i,
            ).to_record()
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return EventJournal(path)


def equivalent_v2_journal(count=10):
    journal = EventJournal()
    for i in range(1, count + 1):
        journal.append(
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={
                "incident_id": f"INC-{i:06d}",
                "severity": 2,
                "city_id": "CITY-1",
                "escalation_level": 0,
            },
        )
    return journal


def test_v1_journal_replays_without_error(tmp_path):
    journal = write_v1_journal(tmp_path / "v1.jsonl")
    projection = ReplayEngine(journal).rebuild_full()
    assert projection.counters["incidents_created"] == 10


def test_v1_and_v2_journals_project_identical_state(tmp_path):
    v1 = ReplayEngine(write_v1_journal(tmp_path / "v1.jsonl")).rebuild_full()
    v2 = ReplayEngine(equivalent_v2_journal()).rebuild_full()
    assert v1.state_digest() == v2.state_digest()


def test_recover_with_checkpoint_and_v1_tail(tmp_path):
    journal = write_v1_journal(tmp_path / "v1.jsonl", count=6)
    store = CheckpointStore(tmp_path / "checkpoints")
    engine = ReplayEngine(journal, store)
    projection = engine.rebuild_full()
    store.save(projection, 3)

    recovered, report = engine.recover()
    assert report.checkpoint_sequence == 3
    assert report.events_replayed == 3
    assert recovered.counters["incidents_created"] == 6


def test_verify_recovery_holds_for_historical_journals(tmp_path):
    journal = write_v1_journal(tmp_path / "v1.jsonl")
    store = CheckpointStore(tmp_path / "checkpoints")
    engine = ReplayEngine(journal, store)
    store.save(engine.rebuild_full(), 5)
    assert engine.verify_recovery()


def test_mixed_version_journal_replays(tmp_path):
    path = tmp_path / "mixed.jsonl"
    write_v1_journal(path, count=4)
    journal = EventJournal(path)
    journal.append(
        tick=20,
        origin="incidents",
        event_type="incident_created",
        payload={
            "incident_id": "INC-000099",
            "severity": 4,
            "city_id": "CITY-2",
            "escalation_level": 1,
        },
    )
    projection = ReplayEngine(journal).rebuild_full()
    assert projection.counters["incidents_created"] == 5


def test_replayed_events_carry_migrated_payloads(tmp_path):
    journal = write_v1_journal(tmp_path / "v1.jsonl", count=1)
    engine = ReplayEngine(journal)
    migrated = engine._runner.migrate_events(journal.events())
    assert migrated[0].version == 2
    assert migrated[0].payload["escalation_level"] == 0


def test_default_runner_is_canonical_chain(tmp_path):
    journal = write_v1_journal(tmp_path / "v1.jsonl", count=1)
    engine = ReplayEngine(journal)
    assert engine._runner.latest_version == 2
