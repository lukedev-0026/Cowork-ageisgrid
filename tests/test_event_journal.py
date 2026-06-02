import dataclasses

import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import Event


def test_append_and_read_back_in_order():
    journal = EventJournal()
    journal.append(tick=1, origin="dispatch", event_type="incident_created", payload={"id": "a"})
    journal.append(tick=2, origin="dispatch", event_type="resource_assigned", payload={"id": "b"})
    types = [e.event_type for e in journal.events()]
    assert types == ["incident_created", "resource_assigned"]
    assert len(journal) == 2


def test_events_are_immutable():
    journal = EventJournal()
    event = journal.append(tick=1, origin="dispatch", event_type="incident_created")
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.tick = 99  # type: ignore[misc]


def test_file_backed_journal_survives_reopen(tmp_path):
    path = tmp_path / "journal.jsonl"
    journal = EventJournal(path)
    journal.append(tick=5, origin="sim", event_type="weather_update", payload={"region": "REG-1"})
    journal.append(tick=6, origin="sim", event_type="road_closed", payload={"road": "ROAD-1"})

    reopened = EventJournal(path)
    assert len(reopened) == 2
    assert reopened.events() == journal.events()


def test_record_roundtrip_preserves_payload():
    event = Event(
        event_id="EVT-1",
        tick=10,
        origin="hospital",
        event_type="admission",
        payload={"patient": {"severity": 4}, "beds_left": 3},
        correlation_id="INC-000001",
    )
    assert Event.from_record(event.to_record()) == event


def test_events_since_tick_filters_inclusively():
    journal = EventJournal()
    for tick in (1, 5, 9):
        journal.append(tick=tick, origin="sim", event_type="heartbeat")
    assert [e.tick for e in journal.events_since_tick(5)] == [5, 9]


def test_event_validation():
    with pytest.raises(ValueError):
        Event(event_id="EVT-1", tick=-1, origin="sim", event_type="x")
    with pytest.raises(ValueError):
        Event(event_id="EVT-1", tick=0, origin="", event_type="x")
    with pytest.raises(ValueError):
        Event(event_id="EVT-1", tick=0, origin="sim", event_type="")


def test_snapshot_is_detached_from_internal_state():
    journal = EventJournal()
    journal.append(tick=1, origin="sim", event_type="heartbeat")
    snapshot = journal.events()
    journal.append(tick=2, origin="sim", event_type="heartbeat")
    assert len(snapshot) == 1
    assert len(journal.events()) == 2


def test_integrity_detects_tick_regression(tmp_path):
    path = tmp_path / "journal.jsonl"
    good = Event(event_id="EVT-a", tick=10, origin="sim", event_type="x")
    bad = Event(event_id="EVT-b", tick=4, origin="sim", event_type="x")
    path.write_text(good.to_record() + "\n" + bad.to_record() + "\n", encoding="utf-8")
    journal = EventJournal(path)
    problems = journal.verify_integrity()
    assert any("tick regression" in p for p in problems)
