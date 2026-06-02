"""In-place journal migration with rollback safety.

The March archive incident taught us that bulk rewrites need an escape
hatch. Migrating a journal in place now:

1. dry-runs the chain and aborts if any event would fail,
2. copies the source to a checksummed backup,
3. writes the migrated journal to a temp file and atomically replaces the
   source,
4. records a manifest (counts, checksums, backup path) next to the journal.

``rollback`` restores the backup only after verifying its checksum still
matches the manifest, so a damaged backup can never be silently promoted.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from aegisgrid.migration.framework import MigrationError, MigrationRunner
from aegisgrid.migration.versions import current_runner, migrate_journal_file


def _file_checksum(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def manifest_path_for(journal_path: Path | str) -> Path:
    journal_path = Path(journal_path)
    return journal_path.with_name(journal_path.name + ".migration.json")


def migrate_in_place(journal_path: Path | str, runner: MigrationRunner | None = None) -> dict:
    journal_path = Path(journal_path)
    runner = runner or current_runner()

    from aegisgrid.events.journal import EventJournal

    report = runner.dry_run(EventJournal(journal_path))
    if report["errors"]:
        raise MigrationError(
            f"dry run found {len(report['errors'])} failing events; aborting before any write"
        )

    backup_path = journal_path.with_name(journal_path.name + ".bak")
    shutil.copyfile(journal_path, backup_path)
    backup_checksum = _file_checksum(backup_path)

    temp_path = journal_path.with_name(journal_path.name + ".migrating")
    file_report = migrate_journal_file(journal_path, temp_path, runner=runner)
    os.replace(temp_path, journal_path)

    manifest = {
        "journal": journal_path.name,
        "backup": backup_path.name,
        "backup_checksum": backup_checksum,
        "migrated_checksum": _file_checksum(journal_path),
        "target_version": runner.latest_version,
        "events": file_report,
    }
    manifest_path_for(journal_path).write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    return manifest


def rollback(journal_path: Path | str) -> dict:
    """Restore the pre-migration journal from its verified backup."""
    journal_path = Path(journal_path)
    manifest_file = manifest_path_for(journal_path)
    if not manifest_file.exists():
        raise MigrationError(f"no migration manifest for {journal_path.name}; nothing to roll back")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    backup_path = journal_path.with_name(manifest["backup"])
    if not backup_path.exists():
        raise MigrationError(f"backup {backup_path.name} is missing; cannot roll back")
    actual = _file_checksum(backup_path)
    if actual != manifest["backup_checksum"]:
        raise MigrationError(
            f"backup {backup_path.name} fails checksum verification; refusing to restore it"
        )
    os.replace(backup_path, journal_path)
    manifest_file.unlink()
    return manifest
