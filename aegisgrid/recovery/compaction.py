"""Journal compaction.

National-tier journals grow by millions of events per simulated week and
cold recovery time grows with them. Once a healthy checkpoint covers a
prefix of the journal, that prefix is dead weight on the recovery path:
compaction moves it to an archive file and rewrites the live journal as a
compaction marker plus the uncovered tail.

Safety rules:

* Never compact past anything but a *healthy* checkpoint (corrupt
  checkpoints are quarantined by the store and do not count).
* The archive is written and fsynced before the live journal is replaced;
  every event exists in exactly one of (archive, live journal) afterwards.
* The marker event carries the checkpoint sequence so reopened journals
  continue numbering correctly even when the tail is empty, and replay
  filters it out exactly like any other already-covered event.
"""

from __future__ import annotations

import os
from pathlib import Path

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.recovery.checkpoint import CheckpointStore

COMPACTION_MARKER_TYPE = "journal_compacted"


class CompactionError(Exception):
    pass


def compact(journal_path: Path | str, store: CheckpointStore) -> dict:
    """Archive every event covered by the newest healthy checkpoint."""
    journal_path = Path(journal_path)
    checkpoint = store.load_latest()
    if checkpoint is None:
        raise CompactionError("no healthy checkpoint; refusing to archive anything")

    journal = EventJournal(journal_path)
    events = journal.events()
    head = [e for e in events if e.sequence <= checkpoint.sequence]
    tail = [e for e in events if e.sequence > checkpoint.sequence]
    already_marker = (
        len(head) == 1 and head[0].event_type == COMPACTION_MARKER_TYPE
    )
    if not head or already_marker:
        return {"archived": 0, "remaining": len(tail), "archive": None}

    archive_path = journal_path.with_name(
        f"{journal_path.name}.archive-{checkpoint.sequence:010d}"
    )
    with archive_path.open("w", encoding="utf-8") as handle:
        for event in head:
            handle.write(event.to_record() + "\n")
        handle.flush()
        os.fsync(handle.fileno())

    marker = Event(
        event_id=f"EVT-{checkpoint.sequence:08d}",
        tick=head[-1].tick,
        origin="journal",
        event_type=COMPACTION_MARKER_TYPE,
        payload={"archived": len(head), "archive": archive_path.name},
        sequence=checkpoint.sequence,
    )
    temp_path = journal_path.with_name(journal_path.name + ".compacting")
    with temp_path.open("w", encoding="utf-8") as handle:
        handle.write(marker.to_record() + "\n")
        for event in tail:
            handle.write(event.to_record() + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp_path, journal_path)

    return {"archived": len(head), "remaining": len(tail), "archive": archive_path.name}


def verify_no_event_lost(journal_path: Path | str, report: dict) -> bool:
    """Archived + remaining must equal what the two files actually hold."""
    journal_path = Path(journal_path)
    live = EventJournal(journal_path)
    live_events = [e for e in live.events() if e.event_type != COMPACTION_MARKER_TYPE]
    if report["archive"] is None:
        return len(live_events) == report["remaining"]
    archive_path = journal_path.with_name(report["archive"])
    archived = sum(
        1 for line in archive_path.read_text(encoding="utf-8").splitlines() if line.strip()
    )
    return archived == report["archived"] and len(live_events) == report["remaining"]
