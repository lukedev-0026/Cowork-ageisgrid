"""Event model.

Every meaningful operational action becomes an immutable event. Events are
the primary source of truth: current state is always derivable from event
history, which is what makes audit, replay and recovery possible.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

# v2 (2026-03): incident_created carries escalation_level; resource_assigned
# carries the originating station_id for jurisdiction reporting.
SCHEMA_VERSION = 2


@dataclass(frozen=True)
class Event:
    event_id: str
    tick: int
    origin: str
    event_type: str
    payload: dict = field(default_factory=dict)
    correlation_id: str = ""
    version: int = SCHEMA_VERSION
    # Journal-assigned monotonic position. 0 means "legacy event written
    # before sequences existed"; the journal assigns 1, 2, 3, ... on append.
    sequence: int = 0

    def __post_init__(self) -> None:
        if self.tick < 0:
            raise ValueError("event tick must be >= 0")
        if not self.event_type:
            raise ValueError("event type must be non-empty")
        if not self.origin:
            raise ValueError("event origin must be non-empty")

    def to_record(self) -> str:
        """Canonical single-line JSON for the journal file."""
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_record(cls, line: str) -> "Event":
        data = json.loads(line)
        return cls(**data)
