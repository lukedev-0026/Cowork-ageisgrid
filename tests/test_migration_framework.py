import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.migration.framework import Migration, MigrationError, MigrationRunner


def add_field(name, value):
    def upgrade(event_type, payload):
        payload[name] = value
        return payload

    return upgrade


def v1_event(eid="EVT-1", payload=None, **overrides):
    defaults = dict(
        event_id=eid, tick=0, origin="sim", event_type="x", payload=payload or {"a": 1}, version=1
    )
    defaults.update(overrides)
    return Event(**defaults)


def test_single_step_migration():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add unit", add_field("unit", "metric")))
    migrated = runner.migrate_event(v1_event())
    assert migrated.version == 2
    assert migrated.payload == {"a": 1, "unit": "metric"}


def test_chained_migrations_apply_in_order():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add b", add_field("b", 2)))
    runner.register(Migration(2, 3, "add c", add_field("c", 3)))
    migrated = runner.migrate_event(v1_event())
    assert migrated.version == 3
    assert migrated.payload == {"a": 1, "b": 2, "c": 3}


def test_current_version_event_is_untouched():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add b", add_field("b", 2)))
    event = Event(
        event_id="EVT-1", tick=0, origin="sim", event_type="x", payload={"z": 9}, version=2
    )
    assert runner.migrate_event(event) == event


def test_source_event_is_never_mutated():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add b", add_field("b", 2)))
    event = v1_event()
    runner.migrate_event(event)
    assert event.payload == {"a": 1}
    assert event.version == 1


def test_non_adjacent_migration_rejected():
    with pytest.raises(MigrationError):
        Migration(1, 3, "skips a version", add_field("x", 1))


def test_chain_gap_detected_at_registration():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "ok", add_field("b", 2)))
    with pytest.raises(MigrationError):
        runner.register(Migration(3, 4, "gap", add_field("d", 4)))


def test_duplicate_from_version_rejected():
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "first", add_field("b", 2)))
    with pytest.raises(MigrationError):
        runner.register(Migration(1, 2, "second", add_field("b2", 2)))


def v1_journal(tmp_path, count=2):
    path = tmp_path / "v1.jsonl"
    records = [v1_event(f"EVT-{i}", payload={"a": i}, tick=i).to_record() for i in range(count)]
    path.write_text("\n".join(records) + "\n", encoding="utf-8")
    return EventJournal(path)


def test_dry_run_reports_versions_and_errors(tmp_path):
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add b", add_field("b", 2)))
    journal = v1_journal(tmp_path)
    report = runner.dry_run(journal)
    assert report["events"] == 2
    assert report["target_version"] == 2
    assert report["errors"] == []
    assert report["by_version"] == {1: 2}


def test_migrate_journal_leaves_source_untouched(tmp_path):
    runner = MigrationRunner()
    runner.register(Migration(1, 2, "add b", add_field("b", 2)))
    journal = v1_journal(tmp_path, count=1)
    migrated = runner.migrate_journal(journal)
    assert migrated[0].version == 2
    assert journal.events()[0].version == 1
