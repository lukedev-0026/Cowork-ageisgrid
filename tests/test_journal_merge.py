"""Regression tests for INC-2026-01-C: divergent national replay.

The national projection is rebuilt from per-region journals. Two replicas
listed the journal files in different order and produced different state
digests; separately, per-journal sequences collide across regions, and the
projection's idempotency silently dropped one region's events. The merge is
now order-independent and namespaces event ids by journal.
"""

import pytest

from aegisgrid.events.journal import EventJournal
from aegisgrid.recovery.replay import merge_journals, rebuild_from_journals


def regional_pair():
    north, south = EventJournal(), EventJournal()
    north.append(
        tick=1, origin="incidents", event_type="incident_created",
        payload={"incident_id": "INC-N-1", "severity": 2, "city_id": "CITY-N"},
    )
    south.append(
        tick=1, origin="incidents", event_type="incident_created",
        payload={"incident_id": "INC-S-1", "severity": 3, "city_id": "CITY-S"},
    )
    north.append(
        tick=2, origin="incidents", event_type="incident_created",
        payload={"incident_id": "INC-N-2", "severity": 1, "city_id": "CITY-N"},
    )
    return north, south


def test_merge_is_independent_of_listing_order():
    north, south = regional_pair()
    forward = rebuild_from_journals([("north", north), ("south", south)])
    backward = rebuild_from_journals([("south", south), ("north", north)])
    assert forward.state_digest() == backward.state_digest()


def test_colliding_sequences_no_longer_drop_events():
    north, south = regional_pair()
    projection = rebuild_from_journals([("north", north), ("south", south)])
    assert projection.counters["incidents_created"] == 3
    assert projection.duplicates_skipped == 0


def test_merged_ids_are_namespaced_and_unique():
    north, south = regional_pair()
    merged = merge_journals([("north", north), ("south", south)])
    ids = [e.event_id for e in merged]
    assert len(ids) == len(set(ids))
    assert all(":" in eid for eid in ids)


def test_global_order_is_tick_then_journal_then_sequence():
    north, south = regional_pair()
    merged = merge_journals([("south", south), ("north", north)])
    keys = [(e.tick, e.event_id.split(":")[0], e.sequence) for e in merged]
    assert keys == sorted(keys)
    assert keys[0][1] == "north"  # same tick: journal name breaks the tie


def test_duplicate_journal_names_rejected():
    north, south = regional_pair()
    with pytest.raises(ValueError):
        merge_journals([("north", north), ("north", south)])


def test_empty_journals_merge_cleanly():
    north, _ = regional_pair()
    merged = merge_journals([("north", north), ("empty", EventJournal())])
    assert len(merged) == 2


def test_single_journal_merge_matches_direct_rebuild_counters():
    north, _ = regional_pair()
    merged = rebuild_from_journals([("north", north)])
    from aegisgrid.projections.state import OperationalProjection

    direct = OperationalProjection.rebuild(north)
    assert merged.counters == direct.counters
