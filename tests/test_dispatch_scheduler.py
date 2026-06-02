import pytest

from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.dispatch.scheduler import DispatchScheduler
from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.resources.model import Resource
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork


def single_city_setup(unit_count):
    network = RoadNetwork()
    network.add_node("city", 0.0, 0.0)
    fleet = [
        Resource(
            resource_id=f"RES-{i:03d}",
            kind="ambulance",
            home_station_id="STN-1",
            home_city_id="city",
            region_id="REG-1",
        )
        for i in range(unit_count)
    ]
    engine = DispatchEngine(fleet, Router(network, RoadConditions(network)))
    return engine, fleet


def incidents_batch(count, severity=Severity.MODERATE):
    out = []
    for i in range(count):
        incident = Incident(
            incident_id=f"INC-{i + 1:06d}",
            created_tick=10,
            city_id="city",
            region_id="REG-1",
            category=Category.MEDICAL,
            subtype="trauma",
            severity=severity,
        )
        incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 10)
        out.append(incident)
    return out


def test_ample_fleet_dispatches_everything():
    engine, _ = single_city_setup(unit_count=20)
    incidents = incidents_batch(10)
    decisions, errors = DispatchScheduler(engine, worker_count=4).run(incidents, tick=10)
    assert errors == []
    assert {d.incident_id for d in decisions} == {i.incident_id for i in incidents}
    assert all(i.status is IncidentStatus.ASSIGNED for i in incidents)


def test_single_worker_matches_engine_outcome():
    engine_a, _ = single_city_setup(unit_count=5)
    engine_b, _ = single_city_setup(unit_count=5)
    batch_a = incidents_batch(8)
    batch_b = incidents_batch(8)

    sequential = engine_a.dispatch_pending(batch_a, tick=10)
    concurrent, errors = DispatchScheduler(engine_b, worker_count=1).run(batch_b, tick=10)
    assert errors == []
    assert {d.incident_id for d in sequential} == {d.incident_id for d in concurrent}


def test_decisions_are_returned_sorted_by_incident_id():
    engine, _ = single_city_setup(unit_count=20)
    decisions, _ = DispatchScheduler(engine, worker_count=4).run(incidents_batch(12), tick=10)
    ids = [d.incident_id for d in decisions]
    assert ids == sorted(ids)


def test_already_assigned_incidents_are_skipped():
    engine, _ = single_city_setup(unit_count=5)
    incidents = incidents_batch(3)
    incidents[0].transition(IncidentStatus.ASSIGNED, 10)
    decisions, errors = DispatchScheduler(engine, worker_count=2).run(incidents, tick=11)
    assert errors == []
    assert {d.incident_id for d in decisions} == {"INC-000002", "INC-000003"}


def test_empty_queue_is_a_no_op():
    engine, _ = single_city_setup(unit_count=2)
    decisions, errors = DispatchScheduler(engine, worker_count=4).run([], tick=10)
    assert decisions == [] and errors == []


def test_worker_count_validation():
    engine, _ = single_city_setup(unit_count=1)
    with pytest.raises(ValueError):
        DispatchScheduler(engine, worker_count=0)


def test_each_incident_handled_exactly_once():
    engine, _ = single_city_setup(unit_count=40)
    incidents = incidents_batch(30)
    decisions, errors = DispatchScheduler(engine, worker_count=8).run(incidents, tick=10)
    assert errors == []
    ids = [d.incident_id for d in decisions]
    assert len(ids) == len(set(ids)) == 30
