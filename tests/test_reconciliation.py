from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.recovery.reconcile import reconcile
from aegisgrid.resources.audit import find_state_inconsistencies
from aegisgrid.resources.model import Resource, ResourceState


def make_resource(rid="RES-001", state=ResourceState.AVAILABLE, incident=None):
    resource = Resource(
        resource_id=rid,
        kind="ambulance",
        home_station_id="STN-1",
        home_city_id="CITY-1",
        region_id="REG-1",
        state=state,
    )
    resource.assigned_incident_id = incident
    return resource


def make_incident(iid="INC-000001", status=IncidentStatus.ASSIGNED):
    return Incident(
        incident_id=iid,
        created_tick=10,
        city_id="CITY-1",
        region_id="REG-1",
        category=Category.MEDICAL,
        subtype="trauma",
        severity=Severity.HIGH,
        status=status,
    )


def test_resource_pointing_at_unknown_incident_is_released():
    resource = make_resource(state=ResourceState.DISPATCHED, incident="INC-ghost")
    report = reconcile([resource], {}, tick=100)
    assert report.repaired == 1
    assert resource.state is ResourceState.AVAILABLE
    assert resource.assigned_incident_id is None


def test_resource_held_by_terminal_incident_is_released():
    incident = make_incident(status=IncidentStatus.CLOSED)
    resource = make_resource(state=ResourceState.ON_SCENE, incident=incident.incident_id)
    report = reconcile([resource], {incident.incident_id: incident}, tick=100)
    assert report.repaired == 1
    assert resource.state is ResourceState.AVAILABLE


def test_release_path_uses_only_legal_transitions():
    resource = make_resource(state=ResourceState.ON_SCENE, incident="INC-ghost")
    reconcile([resource], {}, tick=100)
    states = [s for _, s in resource.state_history]
    assert states[-1] is ResourceState.AVAILABLE
    assert ResourceState.RETURNING in states  # walked the legal route home


def test_assigned_incident_with_no_unit_is_requeued():
    incident = make_incident()
    report = reconcile([], {incident.incident_id: incident}, tick=100)
    assert report.repaired == 1
    assert incident.status is IncidentStatus.AWAITING_ASSIGNMENT


def test_healthy_pairing_is_untouched():
    incident = make_incident()
    resource = make_resource(state=ResourceState.DISPATCHED, incident=incident.incident_id)
    report = reconcile([resource], {incident.incident_id: incident}, tick=100)
    assert report.repaired == 0
    assert resource.state is ResourceState.DISPATCHED
    assert incident.status is IncidentStatus.ASSIGNED


def test_reconciliation_is_idempotent():
    incident = make_incident(status=IncidentStatus.CLOSED)
    resource = make_resource(state=ResourceState.TRAVELLING, incident=incident.incident_id)
    incidents = {incident.incident_id: incident}
    first = reconcile([resource], incidents, tick=100)
    second = reconcile([resource], incidents, tick=101)
    assert first.repaired == 1
    assert second.repaired == 0


def test_fleet_passes_audit_after_reconciliation():
    closed = make_incident("INC-000001", IncidentStatus.CLOSED)
    fleet = [
        make_resource("RES-001", ResourceState.DISPATCHED, "INC-ghost"),
        make_resource("RES-002", ResourceState.ON_SCENE, closed.incident_id),
        make_resource("RES-003"),
    ]
    reconcile(fleet, {closed.incident_id: closed}, tick=100)
    assert find_state_inconsistencies(fleet) == []


def test_actions_are_deterministically_ordered():
    fleet = [
        make_resource("RES-002", ResourceState.DISPATCHED, "INC-ghost"),
        make_resource("RES-001", ResourceState.DISPATCHED, "INC-ghost"),
    ]
    report = reconcile(fleet, {}, tick=100)
    assert [a.subject_id for a in report.actions] == ["RES-001", "RES-002"]
