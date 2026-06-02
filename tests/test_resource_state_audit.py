"""Regression tests for INC-2025-11-C: phantom on-scene units.

The AVAILABLE -> ON_SCENE "fast-track" let a unit reach a scene without any
assignment recorded, so availability dashboards over-counted dispatchable
units. The transition map is now pinned exactly, and the state auditor
detects every engaged-without-assignment combination.
"""

import pytest

from aegisgrid.resources.audit import find_state_inconsistencies
from aegisgrid.resources.model import (
    RESOURCE_TRANSITIONS,
    InvalidResourceTransition,
    Resource,
    ResourceState,
)

S = ResourceState


def make_resource(**overrides):
    defaults = dict(
        resource_id="RES-test0001",
        kind="ambulance",
        home_station_id="STN-1",
        home_city_id="CITY-1",
        region_id="REG-1",
    )
    defaults.update(overrides)
    return Resource(**defaults)


def test_transition_map_is_pinned_exactly():
    expected = {
        S.AVAILABLE: {S.RESERVED, S.UNAVAILABLE, S.MAINTENANCE, S.OFFLINE},
        S.RESERVED: {S.DISPATCHED, S.AVAILABLE},
        S.DISPATCHED: {S.TRAVELLING, S.AVAILABLE},
        S.TRAVELLING: {S.ON_SCENE, S.RETURNING},
        S.ON_SCENE: {S.RETURNING},
        S.RETURNING: {S.AVAILABLE, S.DISPATCHED, S.MAINTENANCE},
        S.UNAVAILABLE: {S.AVAILABLE, S.OFFLINE},
        S.MAINTENANCE: {S.AVAILABLE, S.OFFLINE},
        S.OFFLINE: {S.AVAILABLE},
    }
    assert {k: set(v) for k, v in RESOURCE_TRANSITIONS.items()} == expected


def test_available_to_on_scene_is_now_rejected():
    resource = make_resource()
    with pytest.raises(InvalidResourceTransition):
        resource.transition(S.ON_SCENE, 5)


def test_co_located_unit_must_still_reserve_first():
    resource = make_resource()
    resource.assign("INC-000009", 5)
    resource.transition(S.DISPATCHED, 5)
    resource.transition(S.TRAVELLING, 5)
    resource.transition(S.ON_SCENE, 5)
    assert resource.assigned_incident_id == "INC-000009"


def test_audit_flags_engaged_unit_without_assignment():
    resource = make_resource(state=S.ON_SCENE)
    violations = find_state_inconsistencies([resource])
    assert len(violations) == 1
    assert violations[0].reason == "engaged state without an assignment"


def test_audit_flags_available_unit_holding_assignment():
    resource = make_resource()
    resource.assigned_incident_id = "INC-000123"
    violations = find_state_inconsistencies([resource])
    assert any("available but still holds" in v.reason for v in violations)


def test_audit_flags_offline_unit_holding_assignment():
    resource = make_resource(state=S.OFFLINE)
    resource.assigned_incident_id = "INC-000123"
    violations = find_state_inconsistencies([resource])
    assert any("out-of-service" in v.reason for v in violations)


def test_audit_passes_clean_fleet():
    clean = make_resource()
    engaged = make_resource(resource_id="RES-test0002")
    engaged.assign("INC-000001", 1)
    assert find_state_inconsistencies([clean, engaged]) == []


def test_every_state_remains_reachable_from_available():
    reachable = {S.AVAILABLE}
    frontier = [S.AVAILABLE]
    while frontier:
        state = frontier.pop()
        for nxt in RESOURCE_TRANSITIONS[state]:
            if nxt not in reachable:
                reachable.add(nxt)
                frontier.append(nxt)
    assert reachable == set(S)
