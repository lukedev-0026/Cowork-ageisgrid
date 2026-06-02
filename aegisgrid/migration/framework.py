"""Event schema migration framework.

Journals live for years; event shapes do not. A migration upgrades an event
payload from one schema version to the next. The runner chains migrations so
any historical event can be brought to the current version, which is what
keeps old journals replayable.

Rules:

* Migrations are pure functions of the payload — no I/O, no clock.
* The registered chain must be contiguous (1->2, 2->3, ...). Gaps are a
  configuration error caught at registration, not replay time.
* Migrating a journal never mutates the source; it produces new events.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event


class MigrationError(Exception):
    pass


@dataclass(frozen=True)
class Migration:
    from_version: int
    to_version: int
    description: str
    upgrade: object  # Callable[[str, dict], dict]: (event_type, payload) -> payload

    def __post_init__(self) -> None:
        if self.to_version != self.from_version + 1:
            raise MigrationError(
                f"migrations must step one version: {self.from_version} -> {self.to_version}"
            )


class MigrationRunner:
    def __init__(self) -> None:
        self._migrations: dict[int, Migration] = {}

    def register(self, migration: Migration) -> None:
        if migration.from_version in self._migrations:
            raise MigrationError(f"duplicate migration from v{migration.from_version}")
        self._migrations[migration.from_version] = migration
        self._validate_chain()

    def _validate_chain(self) -> None:
        versions = sorted(self._migrations)
        for left, right in zip(versions, versions[1:]):
            if right != left + 1:
                raise MigrationError(f"migration chain has a gap between v{left} and v{right}")

    @property
    def latest_version(self) -> int:
        if not self._migrations:
            return 1
        return max(self._migrations) + 1

    def migrate_event(self, event: Event) -> Event:
        """Upgrade one event to the latest version. No-op if already there."""
        current = event
        while current.version < self.latest_version:
            migration = self._migrations.get(current.version)
            if migration is None:
                raise MigrationError(
                    f"no migration registered from v{current.version} "
                    f"(event {current.event_id})"
                )
            new_payload = migration.upgrade(current.event_type, dict(current.payload))
            current = dataclasses.replace(
                current, payload=new_payload, version=migration.to_version
            )
        return current

    def migrate_events(self, events) -> tuple[Event, ...]:
        return tuple(self.migrate_event(e) for e in events)

    def migrate_journal(self, journal: EventJournal) -> tuple[Event, ...]:
        """Migrated copy of a journal's events; the source is untouched."""
        return self.migrate_events(journal.events())

    def dry_run(self, journal: EventJournal) -> dict:
        """Validation report without producing output events."""
        by_version: dict[int, int] = {}
        errors: list[str] = []
        for event in journal.events():
            by_version[event.version] = by_version.get(event.version, 0) + 1
            try:
                self.migrate_event(event)
            except MigrationError as exc:
                errors.append(str(exc))
        return {
            "events": len(journal),
            "by_version": dict(sorted(by_version.items())),
            "target_version": self.latest_version,
            "errors": errors,
        }
