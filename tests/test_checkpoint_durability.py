"""Regression tests for INC-2026-01-D: recovery loaded half a checkpoint.

A checkpoint worker was killed mid-write; the truncated JSON sat under the
final filename and the next recovery crashed parsing it. Writes are now
atomic (temp file + rename), checkpoints carry checksums, and load_latest
quarantines corrupt files and falls back to the newest healthy one.
"""

import json

import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.projections.state import OperationalProjection
from aegisgrid.recovery.checkpoint import CheckpointCorrupt, CheckpointStore
from aegisgrid.recovery.replay import ReplayEngine


def projection_with_events(count=10):
    journal = EventJournal()
    for i in range(count):
        journal.append(
            tick=i,
            origin="incidents",
            event_type="incident_created",
            payload={"incident_id": f"INC-{i:06d}", "severity": 1, "city_id": "CITY-1"},
        )
    return journal, OperationalProjection.rebuild(journal)


def test_save_load_roundtrip_with_checksum(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    store.save(projection, 10)
    loaded = store.load(10)
    assert loaded.sequence == 10
    restored = OperationalProjection.from_snapshot(loaded.snapshot)
    assert restored.state_digest() == projection.state_digest()


def test_no_temp_files_left_behind(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    store.save(projection, 1)
    store.save(projection, 2)
    assert list(tmp_path.glob("*.tmp")) == []


def test_truncated_checkpoint_is_detected(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    path = store.save(projection, 5)
    content = path.read_text(encoding="utf-8")
    path.write_text(content[: len(content) // 2], encoding="utf-8")
    with pytest.raises(CheckpointCorrupt):
        store.load(5)


def test_bitflip_fails_checksum(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    path = store.save(projection, 5)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["snapshot"]["counters"]["incidents_created"] += 1  # silent corruption
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(CheckpointCorrupt, match="checksum mismatch"):
        store.load(5)


def test_load_latest_falls_back_past_corrupt_checkpoint(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    store.save(projection, 5)
    newest = store.save(projection, 9)
    newest.write_text("{ not json", encoding="utf-8")

    latest = store.load_latest()
    assert latest is not None
    assert latest.sequence == 5
    assert store.quarantined() == ["checkpoint-0000000009.json.corrupt"]


def test_all_corrupt_means_full_replay(tmp_path):
    journal, projection = projection_with_events(count=8)
    store = CheckpointStore(tmp_path)
    path = store.save(projection, 8)
    path.write_text("garbage", encoding="utf-8")

    recovered, report = ReplayEngine(journal, store).recover()
    assert report.checkpoint_sequence is None
    assert report.events_replayed == 8
    assert recovered.counters["incidents_created"] == 8


def test_missing_checksum_field_is_corrupt(tmp_path):
    _, projection = projection_with_events()
    store = CheckpointStore(tmp_path)
    path = store.save(projection, 3)
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["checksum"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(CheckpointCorrupt, match="missing snapshot or checksum"):
        store.load(3)
