import pytest

from aegisgrid.incidents.model import (
    Category,
    Incident,
    IncidentStatus,
    InvalidTransition,
    Severity,
)


def make_incident(**overrides):
    defaults = dict(
        incident_id="INC-000001",
        created_tick=100,
        city_id="CITY-1",
        region_id="REG-1",
        category=Category.MEDICAL,
        subtype="cardiac_arrest",
        severity=Severity.CRITICAL,
    )
    defaults.update(overrides)
    return Incident(**defaults)


def test_happy_path_lifecycle():
    incident = make_incident()
    for status in (
        IncidentStatus.AWAITING_ASSIGNMENT,
        IncidentStatus.ASSIGNED,
        IncidentStatus.RESPONDING,
        IncidentStatus.IN_PROGRESS,
        IncidentStatus.CONTAINED,
        IncidentStatus.RESOLVED,
        IncidentStatus.CLOSED,
    ):
        incident.transition(status, 100)
    assert incident.status is IncidentStatus.CLOSED
    assert not incident.is_active()


def test_closed_incident_accepts_no_transitions():
    incident = make_incident(status=IncidentStatus.CLOSED)
    with pytest.raises(InvalidTransition):
        incident.transition(IncidentStatus.ASSIGNED, 200)


def test_resolved_cannot_reopen_to_earlier_stage():
    incident = make_incident(status=IncidentStatus.RESOLVED)
    with pytest.raises(InvalidTransition):
        incident.transition(IncidentStatus.IN_PROGRESS, 200)


def test_skipping_assignment_is_rejected():
    incident = make_incident()
    with pytest.raises(InvalidTransition):
        incident.transition(IncidentStatus.RESPONDING, 101)


def test_transition_tick_cannot_go_backwards():
    incident = make_incident()
    incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 110)
    with pytest.raises(InvalidTransition):
        incident.transition(IncidentStatus.ASSIGNED, 105)


def test_escalation_raises_level_and_demand():
    incident = make_incident(status=IncidentStatus.IN_PROGRESS, demand_units=2)
    incident.escalate(150)
    assert incident.status is IncidentStatus.ESCALATED
    assert incident.escalation_level == 1
    assert incident.demand_units == 3


def test_sla_tightens_with_severity():
    low = make_incident(severity=Severity.LOW)
    critical = make_incident(severity=Severity.CRITICAL)
    assert critical.sla_minutes < low.sla_minutes
    assert critical.deadline_tick == critical.created_tick + critical.sla_minutes


def test_demand_units_must_be_positive():
    with pytest.raises(ValueError):
        make_incident(demand_units=0)


def test_history_records_every_transition():
    incident = make_incident()
    incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, 101)
    incident.transition(IncidentStatus.ASSIGNED, 102)
    assert [s for _, s in incident.history] == [
        IncidentStatus.CREATED,
        IncidentStatus.AWAITING_ASSIGNMENT,
        IncidentStatus.ASSIGNED,
    ]
