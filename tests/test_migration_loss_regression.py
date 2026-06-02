"""Regression tests for INC-2026-03-A: archive migration deleted history.

The v1->v2 upcaster raised for legacy assignments without station_id while
the file migrator defaulted to skip-on-error; composed, they silently
deleted 31k dispatch records from the migrated archive. Legacy assignments
now backfill a sentinel station and the migrator refuses to lose events.
"""

import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.migration.framework import Migration, MigrationError, MigrationRunner
from aegisgrid.migration.versions import (
    UNKNOWN_STATION,
    current_runner,
    migrate_journal_file,
)


def legacy_assignment(eid="EVT-legacy", rid="RES-9"):
    return Event(
        event_id=eid,
        tick=4,
        origin="dispatch",
        event_type="resource_assigned",
        payload={"incident_id": "INC-1", "resource_id": rid},
        version=1,
    )


def test_legacy_assignment_backfills_sentinel_station():
    migrated = current_runner().migrate_event(legacy_assignment())
    assert migrated.version == 2
    assert migrated.payload["station_id"] == UNKNOWN_STATION
    assert migrated.payload["resource_id"] == "RES-9"


def test_archive_rewrite_preserves_every_event(tmp_path):
    source = tmp_path / "archive.jsonl"
    records = [legacy_assignment(f"EVT-{i}", f"RES-{i}").to_record() for i in range(50)]
    source.write_text("\n".join(records) + "\n", encoding="utf-8")
    report = migrate_journal_file(source, tmp_path / "migrated.jsonl")
    assert report == {"read": 50, "written": 50, "skipped": 0}
    migrated = EventJournal(tmp_path / "migrated.jsonl")
    assert len(migrated) == 50
    assert all(e.payload["station_id"] == UNKNOWN_STATION for e in migrated.events())


def failing_runner():
    def upgrade(event_type, payload):
        raise MigrationError("cannot upgrade")

    runner = MigrationRunner()
    runner.register(Migration(1, 2, "always fails", upgrade))
    return runner


def test_strict_mode_aborts_before_writing(tmp_path):
    source = tmp_path / "archive.jsonl"
    source.write_text(legacy_assignment().to_record() + "\n", encoding="utf-8")
    destination = tmp_path / "migrated.jsonl"
    with pytest.raises(MigrationError):
        migrate_journal_file(source, destination, runner=failing_runner())
    assert not destination.exists()


def test_skip_mode_is_explicit_and_counts_losses(tmp_path):
    source = tmp_path / "archive.jsonl"
    source.write_text(legacy_assignment().to_record() + "\n", encoding="utf-8")
    report = migrate_journal_file(
        source, tmp_path / "partial.jsonl", runner=failing_runner(), on_error="skip"
    )
    assert report == {"read": 1, "written": 0, "skipped": 1}


def test_invalid_on_error_mode_rejected(tmp_path):
    source = tmp_path / "archive.jsonl"
    source.write_text(legacy_assignment().to_record() + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        migrate_journal_file(source, tmp_path / "out.jsonl", on_error="ignore")


def test_strict_is_the_default(tmp_path):
    source = tmp_path / "archive.jsonl"
    source.write_text(legacy_assignment().to_record() + "\n", encoding="utf-8")
    # The real chain backfills, so strict default succeeds with zero skips.
    report = migrate_journal_file(source, tmp_path / "out.jsonl")
    assert report["skipped"] == 0
    assert report["written"] == report["read"]
