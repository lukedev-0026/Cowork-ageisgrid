"""Operational state projection.

The projection folds the event stream into the "right now" picture that
dashboards and the dispatcher consume: which incidents are open, which
resources are free, how loaded each hospital is. State is always derived
from events — never written directly — so rebuilding from the journal must
produce exactly the state reached incrementally. The state digest is the
canonical way to compare two projections (replay verification, recovery
checks).
"""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event

TERMINAL_INCIDENT_STATUSES = {"resolved", "closed"}

# Bounded window for deduplicating legacy events that carry no sequence.
# Sequenced events are deduplicated exactly via per-journal high-water marks.
LEGACY_ID_WINDOW = 4096


class OperationalProjection:
    def __init__(self) -> None:
        self.incidents: dict[str, dict] = {}
        self.resources: dict[str, dict] = {}
        self.hospital_occupancy: dict[str, int] = {}
        self.closed_roads: set[str] = set()
        self.counters: dict[str, int] = {
            "incidents_created": 0,
            "incidents_resolved": 0,
            "dispatches": 0,
            "resurrections_blocked": 0,
        }
        self.last_applied_tick = -1
        # At-least-once delivery means duplicates are normal, not exceptional
        # (INC-2026-01-B). Deduplication originally kept every applied event
        # id; a 30-hour national soak grew that set to 21M entries (~2 GiB)
        # and checkpoints ballooned with it (INC-2026-04-A). Sequenced events
        # are now deduplicated exactly by per-journal high-water mark (journal
        # order is monotonic per source, so "seen this sequence" is "seen this
        # event"); only legacy sequence-less events use a bounded id window.
        self._sequence_high_water: dict[str, int] = {}
        self._legacy_ids: OrderedDict[str, None] = OrderedDict()
        self.duplicates_skipped = 0
        # Maintained incrementally: dashboards poll active_incidents() after
        # every applied event, and recomputing the view by scanning the full
        # incident map made refresh cost quadratic in incident count
        # (~190s/sim-day at national scale, PERF-2026-04 profile).
        self._active_ids: set[str] = set()

    # -- application --------------------------------------------------------

    def _is_duplicate(self, event: Event) -> bool:
        if event.sequence > 0:
            # Merged streams namespace ids as "<journal>:<id>"; the namespace
            # scopes the sequence high-water mark.
            namespace, sep, _ = event.event_id.partition(":")
            key = namespace if sep else ""
            if event.sequence <= self._sequence_high_water.get(key, 0):
                return True
            self._sequence_high_water[key] = event.sequence
            return False
        if event.event_id in self._legacy_ids:
            return True
        self._legacy_ids[event.event_id] = None
        if len(self._legacy_ids) > LEGACY_ID_WINDOW:
            self._legacy_ids.popitem(last=False)
        return False

    def apply(self, event: Event) -> None:
        if self._is_duplicate(event):
            self.duplicates_skipped += 1
            return
        handler = getattr(self, f"_on_{event.event_type}", None)
        if handler is not None:
            handler(event)
        self.last_applied_tick = max(self.last_applied_tick, event.tick)

    def apply_all(self, events) -> None:
        for event in events:
            self.apply(event)

    @classmethod
    def rebuild(cls, journal: EventJournal) -> "OperationalProjection":
        projection = cls()
        projection.apply_all(journal.events())
        return projection

    # -- handlers ------------------------------------------------------------

    def _is_terminal(self, incident_id: str) -> bool:
        existing = self.incidents.get(incident_id)
        return existing is not None and existing["status"] in TERMINAL_INCIDENT_STATUSES

    def _on_incident_created(self, event: Event) -> None:
        payload = event.payload
        incident_id = payload["incident_id"]
        # Terminal incidents are tombstoned: a late or redelivered create
        # (fresh event id, so dedup cannot catch it) must not resurrect them.
        # The May recovery drill reopened 312 resolved incidents this way
        # (INC-2026-05-A).
        if self._is_terminal(incident_id):
            self.counters["resurrections_blocked"] += 1
            return
        self.incidents[incident_id] = {
            "status": "awaiting_assignment",
            "severity": payload.get("severity", 1),
            "city_id": payload.get("city_id", ""),
            "assigned_resources": [],
            "created_tick": event.tick,
        }
        self._active_ids.add(incident_id)
        self.counters["incidents_created"] += 1

    def _on_incident_status_changed(self, event: Event) -> None:
        incident_id = event.payload["incident_id"]
        incident = self.incidents.get(incident_id)
        if incident is None:
            return
        status = event.payload["status"]
        if self._is_terminal(incident_id) and status not in TERMINAL_INCIDENT_STATUSES:
            self.counters["resurrections_blocked"] += 1
            return
        incident["status"] = status
        if status in TERMINAL_INCIDENT_STATUSES:
            self._active_ids.discard(incident_id)
            self.counters["incidents_resolved"] += 1
        else:
            self._active_ids.add(incident_id)

    def _on_resource_assigned(self, event: Event) -> None:
        payload = event.payload
        incident = self.incidents.get(payload["incident_id"])
        if incident is not None:
            incident["assigned_resources"].append(payload["resource_id"])
        self.resources.setdefault(payload["resource_id"], {})["assigned_incident"] = payload[
            "incident_id"
        ]
        self.resources[payload["resource_id"]]["state"] = "dispatched"
        self.counters["dispatches"] += 1

    def _on_resource_state_changed(self, event: Event) -> None:
        payload = event.payload
        entry = self.resources.setdefault(payload["resource_id"], {})
        entry["state"] = payload["state"]
        if payload["state"] == "available":
            entry["assigned_incident"] = None

    def _on_hospital_admission(self, event: Event) -> None:
        hospital_id = event.payload["hospital_id"]
        self.hospital_occupancy[hospital_id] = self.hospital_occupancy.get(hospital_id, 0) + 1

    def _on_hospital_discharge(self, event: Event) -> None:
        hospital_id = event.payload["hospital_id"]
        current = self.hospital_occupancy.get(hospital_id, 0)
        self.hospital_occupancy[hospital_id] = max(0, current - 1)

    def _on_road_closed(self, event: Event) -> None:
        self.closed_roads.add(event.payload["road_id"])

    def _on_road_reopened(self, event: Event) -> None:
        self.closed_roads.discard(event.payload["road_id"])

    # -- queries --------------------------------------------------------------

    def active_incidents(self) -> dict[str, dict]:
        return {iid: self.incidents[iid] for iid in self._active_ids}

    def engaged_resources(self) -> dict[str, dict]:
        return {
            rid: data
            for rid, data in self.resources.items()
            if data.get("assigned_incident") is not None
        }

    def state_digest(self) -> str:
        """Canonical fingerprint of the projected state."""
        payload = {
            "incidents": self.incidents,
            "resources": self.resources,
            "hospitals": self.hospital_occupancy,
            "closed_roads": sorted(self.closed_roads),
            "counters": self.counters,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    # -- snapshots -------------------------------------------------------------

    def to_snapshot(self) -> dict:
        """JSON-safe snapshot of everything needed to resume projection."""
        return {
            "incidents": self.incidents,
            "resources": self.resources,
            "hospital_occupancy": self.hospital_occupancy,
            "closed_roads": sorted(self.closed_roads),
            "counters": self.counters,
            "last_applied_tick": self.last_applied_tick,
            "sequence_high_water": dict(self._sequence_high_water),
            "legacy_ids": list(self._legacy_ids),
        }

    @classmethod
    def from_snapshot(cls, snapshot: dict) -> "OperationalProjection":
        projection = cls()
        projection.incidents = {k: dict(v) for k, v in snapshot["incidents"].items()}
        projection.resources = {k: dict(v) for k, v in snapshot["resources"].items()}
        projection.hospital_occupancy = dict(snapshot["hospital_occupancy"])
        projection.closed_roads = set(snapshot["closed_roads"])
        projection.counters = dict(snapshot["counters"])
        # Checkpoints written before this counter existed.
        projection.counters.setdefault("resurrections_blocked", 0)
        projection.last_applied_tick = snapshot["last_applied_tick"]
        if "sequence_high_water" in snapshot:
            projection._sequence_high_water = dict(snapshot["sequence_high_water"])
            projection._legacy_ids = OrderedDict((i, None) for i in snapshot["legacy_ids"])
        else:
            # Pre-INC-2026-04-A checkpoint: recover the high-water mark from
            # the journal-format ids it stored, keep the rest in the window.
            for event_id in snapshot.get("applied_ids", []):
                namespace, sep, local = event_id.partition(":")
                key, local_id = (namespace, local) if sep else ("", event_id)
                if local_id.startswith("EVT-") and local_id[4:].isdigit():
                    sequence = int(local_id[4:])
                    if sequence > projection._sequence_high_water.get(key, 0):
                        projection._sequence_high_water[key] = sequence
                else:
                    projection._legacy_ids[event_id] = None
        # Derived, not persisted: older checkpoints stay loadable.
        projection._active_ids = {
            iid
            for iid, data in projection.incidents.items()
            if data["status"] not in TERMINAL_INCIDENT_STATUSES
        }
        return projection
