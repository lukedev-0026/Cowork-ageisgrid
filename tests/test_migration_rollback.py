import json

import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.migration.framework import Migration, MigrationError, MigrationRunner
from aegisgrid.migration.manifest import manifest_path_for, migrate_in_place, rollback


def write_v1_journal(path, count=5):
    lines = [
        Event(
            event_id=f"EVT-{i}",
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 1, "city_id": "C"},
            version=1,
            sequence=i,
        ).to_record()
        for i in range(1, count + 1)
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_in_place_migration_creates_backup_and_manifest(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    manifest = migrate_in_place(journal_path)
    assert (tmp_path / "journal.jsonl.bak").exists()
    assert manifest_path_for(journal_path).exists()
    assert manifest["events"] == {"read": 5, "written": 5, "skipped": 0}
    migrated = EventJournal(journal_path)
    assert all(e.version == 2 for e in migrated.events())


def test_rollback_restores_original_bytes(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    original = journal_path.read_bytes()
    migrate_in_place(journal_path)
    assert journal_path.read_bytes() != original
    rollback(journal_path)
    assert journal_path.read_bytes() == original
    assert not manifest_path_for(journal_path).exists()


def test_rollback_refuses_tampered_backup(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    migrate_in_place(journal_path)
    backup = tmp_path / "journal.jsonl.bak"
    backup.write_text("tampered", encoding="utf-8")
    with pytest.raises(MigrationError, match="checksum"):
        rollback(journal_path)


def test_rollback_without_manifest_fails_cleanly(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    with pytest.raises(MigrationError, match="manifest"):
        rollback(journal_path)


def test_failing_dry_run_aborts_without_touching_source(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    original = journal_path.read_bytes()

    def upgrade(event_type, payload):
        raise MigrationError("nope")

    runner = MigrationRunner()
    runner.register(Migration(1, 2, "always fails", upgrade))
    with pytest.raises(MigrationError, match="dry run"):
        migrate_in_place(journal_path, runner=runner)
    assert journal_path.read_bytes() == original
    assert not (tmp_path / "journal.jsonl.bak").exists()


def test_manifest_checksums_are_accurate(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    manifest = migrate_in_place(journal_path)
    from aegisgrid.migration.manifest import _file_checksum

    assert manifest["migrated_checksum"] == _file_checksum(journal_path)
    assert manifest["target_version"] == 2


def test_double_rollback_fails_cleanly(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    migrate_in_place(journal_path)
    rollback(journal_path)
    with pytest.raises(MigrationError):
        rollback(journal_path)


def test_manifest_is_valid_json_with_expected_keys(tmp_path):
    journal_path = tmp_path / "journal.jsonl"
    write_v1_journal(journal_path)
    migrate_in_place(journal_path)
    manifest = json.loads(manifest_path_for(journal_path).read_text(encoding="utf-8"))
    assert set(manifest) == {
        "journal", "backup", "backup_checksum", "migrated_checksum", "target_version", "events",
    }
