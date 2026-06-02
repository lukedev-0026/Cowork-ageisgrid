import pytest

from aegisgrid.core.rng import RngHub
from aegisgrid.resources.model import (
    KIND_CAPABILITIES,
    InvalidResourceTransition,
    Resource,
    ResourceState,
    generate_fleet,
)
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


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


def build_fleet(seed=2025):
    country = Country.generate(seed, DEV)
    return country, generate_fleet(RngHub(seed), country, country.facilities)


def test_fleet_generation_is_deterministic():
    _, a = build_fleet()
    _, b = build_fleet()
    assert a == b


def test_every_station_bay_yields_a_vehicle():
    country, fleet = build_fleet(7)
    expected = sum(s.vehicle_bays for s in country.facilities.stations)
    assert len(fleet) == expected
    assert len({r.resource_id for r in fleet}) == len(fleet)


def test_fleet_starts_available_at_home():
    _, fleet = build_fleet(11)
    assert all(r.state is ResourceState.AVAILABLE for r in fleet)
    assert all(r.current_city_id == r.home_city_id for r in fleet)
    assert all(r.assigned_incident_id is None for r in fleet)


def test_kinds_and_capabilities_are_valid():
    _, fleet = build_fleet(13)
    for resource in fleet:
        assert resource.kind in KIND_CAPABILITIES
        assert resource.capabilities


def test_full_dispatch_cycle():
    resource = make_resource()
    resource.assign("INC-000001", 10)
    assert resource.state is ResourceState.RESERVED
    resource.transition(ResourceState.DISPATCHED, 11)
    resource.transition(ResourceState.TRAVELLING, 12)
    resource.transition(ResourceState.ON_SCENE, 20)
    resource.transition(ResourceState.RETURNING, 45)
    resource.release(50)
    assert resource.state is ResourceState.AVAILABLE
    assert resource.assigned_incident_id is None


def test_double_assignment_is_rejected():
    resource = make_resource()
    resource.assign("INC-000001", 10)
    with pytest.raises(InvalidResourceTransition):
        resource.assign("INC-000002", 11)


def test_offline_unit_cannot_jump_to_scene():
    resource = make_resource(state=ResourceState.OFFLINE)
    with pytest.raises(InvalidResourceTransition):
        resource.transition(ResourceState.ON_SCENE, 5)


def test_maintenance_cycle():
    resource = make_resource()
    resource.transition(ResourceState.MAINTENANCE, 10)
    resource.transition(ResourceState.AVAILABLE, 200)
    assert resource.state is ResourceState.AVAILABLE


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        make_resource(kind="submarine")


def test_capability_matching():
    ambulance = make_resource()
    assert ambulance.can_serve("ambulance")
    assert ambulance.can_serve("medical")
    assert not ambulance.can_serve("fire")
