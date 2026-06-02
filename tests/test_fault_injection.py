import pytest

from aegisgrid.comms.network import CommsNetwork
from aegisgrid.core.rng import RngHub
from aegisgrid.faults.injector import FAULT_KINDS, FaultInjector, FaultSpec, generate_fault_plan
from aegisgrid.resources.model import ResourceState, generate_fleet
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV

DURATION = 24 * 60


def build(seed=2025):
    country = Country.generate(seed, DEV)
    fleet = generate_fleet(RngHub(seed), country, country.facilities)
    plan = generate_fault_plan(RngHub(seed), country, fleet, DURATION)
    network = CommsNetwork(country.facilities)
    conditions = RoadConditions(country.roads)
    return country, fleet, plan, FaultInjector(plan, network, conditions, fleet), network, conditions


def test_fault_plan_is_deterministic():
    _, _, plan_a, *_ = build()
    _, _, plan_b, *_ = build()
    assert plan_a == plan_b
    assert plan_a, "plan should not be empty at DEV scale"


def test_plan_faults_are_well_formed():
    _, _, plan, *_ = build(7)
    for fault in plan:
        assert fault.kind in FAULT_KINDS
        assert 0 <= fault.start_tick < DURATION
        assert fault.end_tick > fault.start_tick


def test_road_closure_applies_and_reverts():
    _, _, plan, injector, _, conditions = build()
    closure = next(f for f in plan if f.kind == "road_closure")
    injector.process_tick(closure.start_tick)
    assert conditions.is_closed(closure.target_id)
    injector.process_tick(closure.end_tick)
    assert not conditions.is_closed(closure.target_id)


def test_tower_outage_applies_and_reverts():
    country, _, plan, injector, network, _ = build()
    outage = next(f for f in plan if f.kind == "tower_outage")
    tower = next(t for t in country.facilities.towers if t.tower_id == outage.target_id)
    injector.process_tick(outage.start_tick)
    assert outage.target_id not in network.healthy_towers(tower.region_id)
    injector.process_tick(outage.end_tick)
    assert outage.target_id in network.healthy_towers(tower.region_id)


def test_vehicle_breakdown_takes_unit_out_of_service_and_back():
    _, fleet, plan, injector, _, _ = build()
    breakdown = next(f for f in plan if f.kind == "vehicle_breakdown")
    unit = next(r for r in fleet if r.resource_id == breakdown.target_id)
    injector.process_tick(breakdown.start_tick)
    assert unit.state is ResourceState.UNAVAILABLE
    injector.process_tick(breakdown.end_tick)
    assert unit.state is ResourceState.AVAILABLE


def test_congestion_spike_multiplies_travel_time_then_clears():
    country, _, plan, injector, _, conditions = build()
    spike = next(f for f in plan if f.kind == "congestion_spike")
    segment = country.roads.segments[spike.target_id]
    base = segment.base_travel_minutes()
    injector.process_tick(spike.start_tick)
    assert conditions.travel_minutes(segment) == pytest.approx(base * spike.magnitude)
    injector.process_tick(spike.end_tick)
    assert conditions.travel_minutes(segment) == pytest.approx(base)


def test_everything_reverts_by_end_of_window():
    _, fleet, plan, injector, network, conditions = build(11)
    ticks_of_interest = sorted({f.start_tick for f in plan} | {f.end_tick for f in plan})
    for tick in ticks_of_interest:
        injector.process_tick(tick)
    assert injector.active_faults() == []
    assert network.disconnected_regions() == []
    assert all(r.state is ResourceState.AVAILABLE for r in fleet)


def test_fault_spec_validation():
    with pytest.raises(ValueError):
        FaultSpec("alien_invasion", "X", 0, 10)
    with pytest.raises(ValueError):
        FaultSpec("road_closure", "ROAD-1", 10, 10)
