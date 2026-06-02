"""Append-only event journal.

The journal is the system of record. Events are appended, never updated or
deleted. A journal can be memory-only (tests, simulations) or file-backed
(one JSON record per line); a file-backed journal reloads its history on
open, so process restarts lose nothing that was appended.
"""

from __future__ import annotations

from pathlib import Path

from aegisgrid.events.model import Event


class EventJournal:
    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None
        self._events: list[Event] = []
        self._next_sequence = 1
        if self._path is not None and self._path.exists():
            with self._path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if line:
                        self._events.append(Event.from_record(line))
            if self._events:
                self._next_sequence = max(e.sequence for e in self._events) + 1

    def __len__(self) -> int:
        return len(self._events)

    def append(
        self,
        *,
        tick: int,
        origin: str,
        event_type: str,
        payload: dict | None = None,
        correlation_id: str = "",
    ) -> Event:
        # Ids were originally derived from (origin, type, tick, correlation),
        # which collided the moment one source emitted two identical-shaped
        # events in the same simulated minute (INC-2025-12-C). The journal now
        # owns identity: a monotonic sequence makes every append unique while
        # staying deterministic for identical append orders.
        sequence = self._next_sequence
        self._next_sequence += 1
        event = Event(
            event_id=f"EVT-{sequence:08d}",
            tick=tick,
            origin=origin,
            event_type=event_type,
            payload=payload or {},
            correlation_id=correlation_id,
            sequence=sequence,
        )
        self._events.append(event)
        if self._path is not None:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(event.to_record() + "\n")
        return event

    def events(self) -> tuple[Event, ...]:
        """Immutable snapshot of the full history, in append order."""
        return tuple(self._events)

    def events_since_tick(self, tick: int) -> tuple[Event, ...]:
        return tuple(e for e in self._events if e.tick >= tick)

    def verify_integrity(self) -> list[str]:
        """Return human-readable descriptions of integrity violations."""
        problems: list[str] = []
        seen: set[str] = set()
        last_tick = -1
        last_sequence = 0
        for event in self._events:
            if event.event_id in seen:
                problems.append(f"duplicate event id {event.event_id}")
            seen.add(event.event_id)
            if event.tick < last_tick:
                problems.append(
                    f"tick regression at {event.event_id}: {event.tick} after {last_tick}"
                )
            if event.sequence and event.sequence <= last_sequence:
                problems.append(
                    f"sequence not increasing at {event.event_id}: "
                    f"{event.sequence} after {last_sequence}"
                )
            last_sequence = max(last_sequence, event.sequence)
            last_tick = max(last_tick, event.tick)
        return problems
