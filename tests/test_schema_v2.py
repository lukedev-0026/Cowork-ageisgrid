from aegisgrid.events.journal import EventJournal
from aegisgrid.events.model import SCHEMA_VERSION, Event
from aegisgrid.migration.versions import current_runner, migrate_journal_file


def v1_incident(eid="EVT-old-1", iid="INC-000001"):
    return Event(
        event_id=eid,
        tick=5,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": iid, "severity": 3, "city_id": "CITY-1"},
        version=1,
    )


def test_new_appends_are_v2():
    journal = EventJournal()
    event = journal.append(tick=1, origin="incidents", event_type="incident_created")
    assert event.version == SCHEMA_VERSION == 2


def test_v1_incident_gains_escalation_level():
    migrated = current_runner().migrate_event(v1_incident())
    assert migrated.version == 2
    assert migrated.payload["escalation_level"] == 0
    assert migrated.payload["severity"] == 3


def test_v2_incident_with_escalation_is_untouched():
    event = Event(
        event_id="EVT-new",
        tick=9,
        origin="incidents",
        event_type="incident_created",
        payload={"incident_id": "INC-2", "severity": 4, "city_id": "C", "escalation_level": 2},
        version=2,
    )
    assert current_runner().migrate_event(event) == event


def test_assignment_with_station_id_migrates_cleanly():
    event = Event(
        event_id="EVT-a",
        tick=7,
        origin="dispatch",
        event_type="resource_assigned",
        payload={"incident_id": "INC-1", "resource_id": "RES-1", "station_id": "STN-1"},
        version=1,
    )
    migrated = current_runner().migrate_event(event)
    assert migrated.version == 2
    assert migrated.payload["station_id"] == "STN-1"


def test_unrelated_event_types_pass_through():
    event = Event(
        event_id="EVT-w",
        tick=3,
        origin="roads",
        event_type="road_closed",
        payload={"road_id": "ROAD-9"},
        version=1,
    )
    migrated = current_runner().migrate_event(event)
    assert migrated.version == 2
    assert migrated.payload == {"road_id": "ROAD-9"}


def test_journal_file_rewrite_produces_v2(tmp_path):
    source = tmp_path / "old.jsonl"
    source.write_text(
        v1_incident("EVT-1", "INC-1").to_record() + "\n"
        + v1_incident("EVT-2", "INC-2").to_record() + "\n",
        encoding="utf-8",
    )
    destination = tmp_path / "new.jsonl"
    report = migrate_journal_file(source, destination)
    assert report == {"read": 2, "written": 2, "skipped": 0}
    migrated = EventJournal(destination)
    assert all(e.version == 2 for e in migrated.events())
    assert all("escalation_level" in e.payload for e in migrated.events())


def test_source_journal_file_is_untouched(tmp_path):
    source = tmp_path / "old.jsonl"
    original = v1_incident().to_record() + "\n"
    source.write_text(original, encoding="utf-8")
    migrate_journal_file(source, tmp_path / "new.jsonl")
    assert source.read_text(encoding="utf-8") == original
