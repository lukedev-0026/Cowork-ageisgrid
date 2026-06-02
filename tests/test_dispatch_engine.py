import pytest

from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.resources.model import Resource, ResourceState
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork, RoadSegment


def line_network():
    """near --(30min)-- mid --(60min)-- far"""
    network = RoadNetwork()
    for node, x in (("near", 0.0), ("mid", 40.0), ("far", 120.0)):
        network.add_node(node, x, 0.0)
    network.add_segment(RoadSegment("r1", "mid", "near", 40.0, "regional"))
    network.add_segment(RoadSegment("r2", "far", "mid", 80.0, "regional"))
    return network, RoadConditions(network)


def ambulance(rid, city):
    return Resource(
        resource_id=rid,
        kind="ambulance",
        home_station_id="STN-1",
        home_city_id=city,
        region_id="REG-1",
    )


def medical_incident(iid="INC-000001", city="mid", severity=Severity.HIGH, demand=1):
    incident = Incident(
        incident_id=iid,
        created_tick=10,
        city_id=city,
        region_id="REG-1",
        category=Category.MEDICAL,
        subtype="trauma",
        severity=severity,
        demand_units=demand,
    )
    incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 10)
    return incident


def make_engine(fleet):
    network, conditions = line_network()
    return DispatchEngine(fleet, Router(network, conditions))


def test_nearest_capable_unit_is_chosen():
    near, far = ambulance("RES-near", "near"), ambulance("RES-far", "far")
    engine = make_engine([far, near])
    decision = engine.dispatch(medical_incident(), tick=10)
    assert decision.resource_ids == ("RES-near",)
    assert decision.eta_minutes == pytest.approx(30.0)


def test_assignment_updates_incident_and_resource_state():
    unit = ambulance("RES-1", "near")
    incident = medical_incident()
    make_engine([unit]).dispatch(incident, tick=10)
    assert incident.status is IncidentStatus.ASSIGNED
    assert unit.state is ResourceState.DISPATCHED
    assert unit.assigned_incident_id == incident.incident_id


def test_no_capable_unit_returns_none_and_leaves_incident_waiting():
    fire_engine = Resource(
        resource_id="RES-fire",
        kind="fire_engine",
        home_station_id="STN-1",
        home_city_id="near",
        region_id="REG-1",
    )
    incident = medical_incident()
    assert make_engine([fire_engine]).dispatch(incident, tick=10) is None
    assert incident.status is IncidentStatus.AWAITING_ASSIGNMENT


def test_busy_units_are_not_candidates():
    unit = ambulance("RES-1", "near")
    unit.assign("INC-other", 5)
    incident = medical_incident()
    assert make_engine([unit]).dispatch(incident, tick=10) is None


def test_multi_unit_demand_with_shortfall():
    a, b = ambulance("RES-a", "near"), ambulance("RES-b", "far")
    incident = medical_incident(demand=3)
    decision = make_engine([a, b]).dispatch(incident, tick=10)
    assert set(decision.resource_ids) == {"RES-a", "RES-b"}
    assert decision.shortfall == 1


def test_equal_distance_ties_break_on_resource_id():
    a, b = ambulance("RES-b", "near"), ambulance("RES-a", "near")
    decision = make_engine([a, b]).dispatch(medical_incident(), tick=10)
    assert decision.resource_ids == ("RES-a",)


def test_dispatch_requires_awaiting_status():
    incident = medical_incident()
    incident.transition(IncidentStatus.ASSIGNED, 10)
    with pytest.raises(ValueError):
        make_engine([ambulance("RES-1", "near")]).dispatch(incident, tick=11)


def test_dispatch_pending_processes_queue():
    fleet = [ambulance("RES-1", "near"), ambulance("RES-2", "mid")]
    first = medical_incident("INC-000001", city="near")
    second = medical_incident("INC-000002", city="mid")
    decisions = make_engine(fleet).dispatch_pending([first, second], tick=10)
    assert len(decisions) == 2
    assert first.status is IncidentStatus.ASSIGNED
    assert second.status is IncidentStatus.ASSIGNED
