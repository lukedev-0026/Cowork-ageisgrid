"""Regression tests for INC-2025-12-A: critical incidents starved by queue order.

A burst of low-severity incidents arriving first drained every available
unit, and a cardiac arrest logged seconds later waited behind them. The
dispatch queue is now ordered by severity, then deadline, then id - arrival
order must never influence who gets the last ambulance.
"""

from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.resources.model import Resource
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork


def single_city_engine(unit_count):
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
    return DispatchEngine(fleet, Router(network, RoadConditions(network))), fleet


def incident(iid, severity, created_tick=10):
    inc = Incident(
        incident_id=iid,
        created_tick=created_tick,
        city_id="city",
        region_id="REG-1",
        category=Category.MEDICAL,
        subtype="trauma",
        severity=severity,
    )
    inc.transition(IncidentStatus.AWAITING_ASSIGNMENT, created_tick)
    return inc


def test_critical_beats_earlier_minor_when_units_scarce():
    engine, _ = single_city_engine(1)
    minor = incident("INC-000001", Severity.LOW, created_tick=5)
    critical = incident("INC-000002", Severity.CRITICAL, created_tick=9)
    decisions = engine.dispatch_pending([minor, critical], tick=10)
    assert [d.incident_id for d in decisions] == ["INC-000002"]
    assert critical.status is IncidentStatus.ASSIGNED
    assert minor.status is IncidentStatus.AWAITING_ASSIGNMENT


def test_arrival_order_does_not_change_outcome():
    outcomes = []
    for ordering in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
        engine, _ = single_city_engine(2)
        incidents = [
            incident("INC-000001", Severity.LOW),
            incident("INC-000002", Severity.CATASTROPHIC),
            incident("INC-000003", Severity.HIGH),
        ]
        shuffled = [incidents[i] for i in ordering]
        decisions = engine.dispatch_pending(shuffled, tick=10)
        outcomes.append(tuple(sorted(d.incident_id for d in decisions)))
    assert len(set(outcomes)) == 1
    assert outcomes[0] == ("INC-000002", "INC-000003")


def test_equal_severity_earlier_deadline_first():
    engine, _ = single_city_engine(1)
    older = incident("INC-000002", Severity.HIGH, created_tick=3)
    newer = incident("INC-000001", Severity.HIGH, created_tick=8)
    decisions = engine.dispatch_pending([newer, older], tick=10)
    assert [d.incident_id for d in decisions] == ["INC-000002"]


def test_equal_severity_and_deadline_breaks_on_id():
    engine, _ = single_city_engine(1)
    a = incident("INC-000009", Severity.HIGH)
    b = incident("INC-000004", Severity.HIGH)
    decisions = engine.dispatch_pending([a, b], tick=10)
    assert [d.incident_id for d in decisions] == ["INC-000004"]


def test_minor_incidents_still_served_when_capacity_allows():
    engine, _ = single_city_engine(3)
    incidents = [
        incident("INC-000001", Severity.LOW),
        incident("INC-000002", Severity.CRITICAL),
    ]
    decisions = engine.dispatch_pending(incidents, tick=10)
    assert {d.incident_id for d in decisions} == {"INC-000001", "INC-000002"}


def test_queue_order_is_pure_and_does_not_mutate_input():
    engine, _ = single_city_engine(0)
    incidents = [
        incident("INC-000001", Severity.LOW),
        incident("INC-000002", Severity.CRITICAL),
    ]
    snapshot = list(incidents)
    ordered = engine.queue_order(incidents)
    assert incidents == snapshot
    assert [i.incident_id for i in ordered] == ["INC-000002", "INC-000001"]
