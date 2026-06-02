"""Migration property tests and the golden v1 corpus.

The corpus below is a frozen sample of real v1 event shapes from the
January archives. If migrating it ever produces a different result, we have
changed history semantics — that is a release blocker, not a test to update
casually.
"""

import hashlib
import json

from aegisgrid.events.model import Event
from aegisgrid.migration.versions import UNKNOWN_STATION, current_runner

GOLDEN_V1_RECORDS = [
    {
        "event_id": "EVT-00000101", "tick": 480, "origin": "incidents",
        "event_type": "incident_created", "version": 1, "sequence": 101, "correlation_id": "INC-009001",
        "payload": {"incident_id": "INC-009001", "severity": 4, "city_id": "CITY-3f00aa11"},
    },
    {
        "event_id": "EVT-00000102", "tick": 481, "origin": "dispatch",
        "event_type": "resource_assigned", "version": 1, "sequence": 102, "correlation_id": "INC-009001",
        "payload": {"incident_id": "INC-009001", "resource_id": "RES-77ab12cd"},
    },
    {
        "event_id": "EVT-00000103", "tick": 482, "origin": "dispatch",
        "event_type": "resource_assigned", "version": 1, "sequence": 103, "correlation_id": "INC-009002",
        "payload": {"incident_id": "INC-009002", "resource_id": "RES-12345678", "station_id": "STN-aa11bb22"},
    },
    {
        "event_id": "EVT-00000104", "tick": 500, "origin": "roads",
        "event_type": "road_closed", "version": 1, "sequence": 104, "correlation_id": "",
        "payload": {"road_id": "ROAD-deadbeef"},
    },
    {
        "event_id": "EVT-00000105", "tick": 520, "origin": "hospital",
        "event_type": "hospital_admission", "version": 1, "sequence": 105, "correlation_id": "INC-009001",
        "payload": {"hospital_id": "HOSP-55ccdd66"},
    },
]

def corpus_events():
    return [Event(**record) for record in GOLDEN_V1_RECORDS]


def migrated_corpus():
    return current_runner().migrate_events(corpus_events())


def corpus_digest(events):
    hasher = hashlib.sha256()
    for event in events:
        hasher.update(json.dumps(event.payload, sort_keys=True).encode("utf-8"))
    return hasher.hexdigest()


def test_golden_corpus_migrates_deterministically():
    assert corpus_digest(migrated_corpus()) == corpus_digest(migrated_corpus())


def test_golden_corpus_expected_shapes():
    migrated = migrated_corpus()
    incident = migrated[0]
    assert incident.payload["escalation_level"] == 0
    legacy_assignment = migrated[1]
    assert legacy_assignment.payload["station_id"] == UNKNOWN_STATION
    modern_assignment = migrated[2]
    assert modern_assignment.payload["station_id"] == "STN-aa11bb22"
    assert migrated[3].payload == {"road_id": "ROAD-deadbeef"}
    assert migrated[4].payload == {"hospital_id": "HOSP-55ccdd66"}


def test_migration_is_idempotent():
    runner = current_runner()
    once = runner.migrate_events(corpus_events())
    twice = runner.migrate_events(once)
    assert once == twice


def test_count_is_preserved():
    assert len(migrated_corpus()) == len(GOLDEN_V1_RECORDS)


def test_versions_are_monotone_and_final():
    runner = current_runner()
    for event in migrated_corpus():
        assert event.version == runner.latest_version


def test_payload_keys_only_grow():
    for original, migrated in zip(corpus_events(), migrated_corpus()):
        assert set(original.payload) <= set(migrated.payload)
        for key, value in original.payload.items():
            assert migrated.payload[key] == value


def test_identity_metadata_is_untouched():
    for original, migrated in zip(corpus_events(), migrated_corpus()):
        assert migrated.event_id == original.event_id
        assert migrated.tick == original.tick
        assert migrated.sequence == original.sequence
        assert migrated.correlation_id == original.correlation_id
        assert migrated.origin == original.origin
        assert migrated.event_type == original.event_type
