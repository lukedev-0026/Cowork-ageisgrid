"""Checkpoint storage.

Rebuilding a national-tier projection from a cold journal takes minutes; a
checkpoint pins the projected state at a journal sequence so recovery only
replays the tail.

Durability rules (added after INC-2026-01-D, where a worker died mid-write
and recovery loaded half a checkpoint):

* Writes are atomic: serialize to a temp file in the same directory, then
  ``os.replace`` onto the final name. A reader can never observe a partial
  checkpoint under its final name.
* Every checkpoint embeds a SHA-256 of its snapshot. Corruption that slips
  past atomicity (disk faults, manual edits) is detected on load.
* ``load_latest`` quarantines corrupt files (renamed ``*.corrupt``) and falls
  back to the newest healthy checkpoint instead of failing recovery.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from aegisgrid.projections.state import OperationalProjection


class CheckpointCorrupt(Exception):
    pass


def _snapshot_checksum(snapshot: dict) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Checkpoint:
    sequence: int
    snapshot: dict


class CheckpointStore:
    def __init__(self, directory: Path | str) -> None:
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, sequence: int) -> Path:
        return self._dir / f"checkpoint-{sequence:010d}.json"

    def save(self, projection: OperationalProjection, sequence: int) -> Path:
        if sequence < 0:
            raise ValueError("checkpoint sequence must be >= 0")
        snapshot = projection.to_snapshot()
        payload = {
            "sequence": sequence,
            "snapshot": snapshot,
            "checksum": _snapshot_checksum(snapshot),
        }
        path = self._path_for(sequence)
        tmp_path = path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        return path

    def list_sequences(self) -> list[int]:
        sequences = []
        for path in self._dir.glob("checkpoint-*.json"):
            try:
                sequences.append(int(path.stem.split("-")[1]))
            except (IndexError, ValueError):
                continue
        return sorted(sequences)

    def load(self, sequence: int) -> Checkpoint:
        path = self._path_for(sequence)
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise CheckpointCorrupt(f"{path.name}: unreadable ({exc})") from exc
        expected = payload.get("checksum")
        snapshot = payload.get("snapshot")
        if snapshot is None or expected is None:
            raise CheckpointCorrupt(f"{path.name}: missing snapshot or checksum")
        actual = _snapshot_checksum(snapshot)
        if actual != expected:
            raise CheckpointCorrupt(
                f"{path.name}: checksum mismatch (expected {expected[:12]}, got {actual[:12]})"
            )
        return Checkpoint(sequence=payload["sequence"], snapshot=snapshot)

    def load_latest(self) -> Checkpoint | None:
        """Newest healthy checkpoint; corrupt files are quarantined, not fatal."""
        for sequence in reversed(self.list_sequences()):
            try:
                return self.load(sequence)
            except CheckpointCorrupt:
                self._quarantine(sequence)
        return None

    def _quarantine(self, sequence: int) -> None:
        path = self._path_for(sequence)
        target = path.with_suffix(".json.corrupt")
        if target.exists():
            target.unlink()
        path.rename(target)

    def quarantined(self) -> list[str]:
        return sorted(p.name for p in self._dir.glob("*.corrupt"))
