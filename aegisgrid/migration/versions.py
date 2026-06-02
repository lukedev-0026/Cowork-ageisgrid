"""Registered schema migrations.

The canonical migration chain for AegisGrid journals. ``current_runner``
returns a runner loaded with every registered migration; journal tooling and
replay go through it rather than building their own chains.
"""

from __future__ import annotations

from pathlib import Path

from aegisgrid.events.journal import EventJournal
from aegisgrid.migration.framework import Migration, MigrationError, MigrationRunner


# Sentinel for v1 assignments whose station can no longer be determined.
# Reports group these separately rather than guessing a jurisdiction.
UNKNOWN_STATION = "STN-UNKNOWN"


def _upgrade_v1_to_v2(event_type: str, payload: dict) -> dict:
    if event_type == "incident_created":
        payload.setdefault("escalation_level", 0)
    if event_type == "resource_assigned":
        # Raising here looked principled but in practice deleted history:
        # the archive migrator skipped every pre-v2 assignment and 31k
        # dispatch records vanished from the archive (INC-2026-03-A).
        # An assignment with an unknown station is still an assignment.
        payload.setdefault("station_id", UNKNOWN_STATION)
    return payload


V1_TO_V2 = Migration(
    from_version=1,
    to_version=2,
    description="incident escalation_level; mandatory station_id on assignments",
    upgrade=_upgrade_v1_to_v2,
)


def current_runner() -> MigrationRunner:
    runner = MigrationRunner()
    runner.register(V1_TO_V2)
    return runner


def migrate_journal_file(
    source: Path | str,
    destination: Path | str,
    runner: MigrationRunner | None = None,
    on_error: str = "strict",
) -> dict:
    """Rewrite a journal file at the latest schema version.

    Migration must never silently lose history (INC-2026-03-A): the default
    is strict — any event that fails to migrate aborts the rewrite before
    the destination is written. ``on_error="skip"`` remains for forensic
    tooling that explicitly wants a partial copy; skipped counts are
    reported. The source file is never modified either way.
    """
    if on_error not in ("strict", "skip"):
        raise ValueError(f"on_error must be 'strict' or 'skip', got {on_error!r}")
    runner = runner or current_runner()
    journal = EventJournal(source)
    migrated = []
    skipped = 0
    for event in journal.events():
        try:
            migrated.append(runner.migrate_event(event))
        except MigrationError:
            if on_error == "strict":
                raise
            skipped += 1
    if on_error == "strict" and len(migrated) != len(journal):
        raise MigrationError(
            f"migration would lose events: read {len(journal)}, kept {len(migrated)}"
        )
    destination = Path(destination)
    with destination.open("w", encoding="utf-8") as handle:
        for event in migrated:
            handle.write(event.to_record() + "\n")
    return {"read": len(journal), "written": len(migrated), "skipped": skipped}
