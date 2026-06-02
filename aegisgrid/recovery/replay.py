"""Recovery by checkpoint restoration plus journal tail replay.

Crash recovery contract: a recovered projection must be indistinguishable
from one that never crashed. We restore the newest checkpoint and replay
every journal event after its sequence; idempotent application makes
boundary overlaps harmless.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event
from aegisgrid.projections.state import OperationalProjection
from aegisgrid.recovery.checkpoint import CheckpointStore


def merge_journals(named_journals) -> tuple[Event, ...]:
    """Deterministically merge several journals into one replayable stream.

    Regional deployments keep per-region journals; the national projection
    replays all of them. Two hazards (INC-2026-01-C):

    * Merge order must not depend on how the caller listed the journals —
      replaying [north, south] and [south, north] diverged by digest.
    * Sequences are per-journal, so ids collide across journals and the
      projection's idempotency silently dropped one region's events.

    Events are re-stamped with a journal-namespaced id and globally ordered
    by (tick, journal name, sequence).
    """
    keyed: list[tuple[int, str, int, Event]] = []
    seen_names: set[str] = set()
    for name, journal in named_journals:
        if not name:
            raise ValueError("journal name must be non-empty")
        if name in seen_names:
            raise ValueError(f"duplicate journal name: {name}")
        seen_names.add(name)
        for event in journal.events():
            stamped = dataclasses.replace(event, event_id=f"{name}:{event.event_id}")
            keyed.append((event.tick, name, event.sequence, stamped))
    keyed.sort(key=lambda item: item[:3])
    return tuple(item[3] for item in keyed)


def rebuild_from_journals(named_journals) -> OperationalProjection:
    projection = OperationalProjection()
    projection.apply_all(merge_journals(named_journals))
    return projection


@dataclass(frozen=True)
class RecoveryReport:
    checkpoint_sequence: int | None
    events_replayed: int
    digest: str


class ReplayEngine:
    """Recovery engine.

    Every event passes through the schema migration chain before application
    (INC-2026-03-B: a node recovering from a pre-v2 journal crashed on
    payloads missing v2 fields). ``runner=None`` uses the canonical chain;
    pass an explicit runner only in migration tooling tests.
    """

    def __init__(
        self,
        journal: EventJournal,
        store: CheckpointStore | None = None,
        runner=None,
    ) -> None:
        from aegisgrid.migration.versions import current_runner

        self._journal = journal
        self._store = store
        self._runner = runner if runner is not None else current_runner()

    def rebuild_full(self) -> OperationalProjection:
        """Cold rebuild from the first event. Slow but always correct."""
        projection = OperationalProjection()
        projection.apply_all(self._runner.migrate_events(self._journal.events()))
        return projection

    def recover(self) -> tuple[OperationalProjection, RecoveryReport]:
        checkpoint = self._store.load_latest() if self._store is not None else None
        if checkpoint is None:
            projection = OperationalProjection()
            tail = self._journal.events()
        else:
            projection = OperationalProjection.from_snapshot(checkpoint.snapshot)
            tail = tuple(
                e for e in self._journal.events() if e.sequence > checkpoint.sequence
            )
        projection.apply_all(self._runner.migrate_events(tail))
        report = RecoveryReport(
            checkpoint_sequence=checkpoint.sequence if checkpoint else None,
            events_replayed=len(tail),
            digest=projection.state_digest(),
        )
        return projection, report

    def verify_recovery(self) -> bool:
        """A recovered projection must match a cold rebuild exactly."""
        recovered, _ = self.recover()
        return recovered.state_digest() == self.rebuild_full().state_digest()
