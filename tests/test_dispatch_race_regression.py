"""Regression tests for the 2026-01-10 SEV-1 dispatch race.

Workers raced check-then-act on resource availability: the loser threw
InvalidResourceTransition and its incident went unserved; one interleaving
double-booked a unit. Leases make unit claims atomic. The stress tests here
contend a deliberately scarce fleet across many workers and rounds - they
flaked roughly 1-in-3 before the fix.
"""

import pytest

from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.dispatch.leases import LeaseError, LeaseRegistry
from aegisgrid.dispatch.scheduler import DispatchScheduler
from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.resources.model import Resource
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.roads import RoadNetwork


def scarce_setup(units=10):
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
        for i in range(units)
    ]
    return DispatchEngine(fleet, Router(network, RoadConditions(network))), fleet


def burst(count):
    incidents = []
    for i in range(count):
        incident = Incident(
            incident_id=f"INC-{i + 1:06d}",
            created_tick=10,
            city_id="city",
            region_id="REG-1",
            category=Category.MEDICAL,
            subtype="trauma",
            severity=Severity.HIGH,
        )
        incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 10)
        incidents.append(incident)
    return incidents


def test_contended_dispatch_produces_no_worker_errors():
    for _ in range(5):
        engine, _ = scarce_setup(units=10)
        decisions, errors = DispatchScheduler(engine, worker_count=8).run(burst(50), tick=10)
        assert errors == []
        assert len(decisions) == 10  # exactly the fleet size, nothing lost


def test_no_unit_is_ever_claimed_twice():
    for _ in range(5):
        engine, fleet = scarce_setup(units=10)
        decisions, _ = DispatchScheduler(engine, worker_count=8).run(burst(50), tick=10)
        claimed = [rid for d in decisions for rid in d.resource_ids]
        assert len(claimed) == len(set(claimed))
        for resource in fleet:
            assignments = [
                d.incident_id for d in decisions if resource.resource_id in d.resource_ids
            ]
            assert len(assignments) <= 1


def test_fleet_state_is_consistent_after_contention():
    engine, fleet = scarce_setup(units=6)
    DispatchScheduler(engine, worker_count=8).run(burst(30), tick=10)
    from aegisgrid.resources.audit import find_state_inconsistencies

    assert find_state_inconsistencies(fleet) == []


def test_lease_acquire_is_exclusive():
    leases = LeaseRegistry()
    assert leases.try_acquire("RES-1", "INC-a")
    assert not leases.try_acquire("RES-1", "INC-b")
    assert leases.holder("RES-1") == "INC-a"


def test_lease_reacquire_by_same_owner_is_idempotent():
    leases = LeaseRegistry()
    assert leases.try_acquire("RES-1", "INC-a")
    assert leases.try_acquire("RES-1", "INC-a")


def test_only_holder_can_release():
    leases = LeaseRegistry()
    leases.try_acquire("RES-1", "INC-a")
    with pytest.raises(LeaseError):
        leases.release("RES-1", "INC-b")
    leases.release("RES-1", "INC-a")
    assert leases.holder("RES-1") is None
    assert leases.try_acquire("RES-1", "INC-b")


def test_releasing_unheld_lease_raises():
    with pytest.raises(LeaseError):
        LeaseRegistry().release("RES-9", "INC-a")


def test_leases_released_after_successful_dispatch():
    engine, _ = scarce_setup(units=2)
    decisions, errors = DispatchScheduler(engine, worker_count=2).run(burst(2), tick=10)
    assert errors == []
    assert engine._leases.active_leases() == {}
