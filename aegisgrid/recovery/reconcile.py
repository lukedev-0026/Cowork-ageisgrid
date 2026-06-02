"""State reconciliation.

Crashed workers and interrupted recoveries leave operational debris:
resources still pointing at incidents that resolved (or never made it into
the journal), incidents marked assigned with no engaged unit. The
reconciler repairs both directions using only legal state transitions — it
walks the shortest valid path through the resource state machine rather
than teleporting state, so every repair is auditable in the unit's history.

Follow-up to the 2026-01-10 dispatch race postmortem.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from aegisgrid.incidents.model import Incident, IncidentStatus
from aegisgrid.resources.model import RESOURCE_TRANSITIONS, Resource, ResourceState


@dataclass(frozen=True)
class RepairAction:
    kind: str
    subject_id: str
    detail: str


@dataclass
class ReconciliationReport:
    actions: list[RepairAction]

    @property
    def repaired(self) -> int:
        return len(self.actions)


def _legal_path_to(resource: Resource, target: ResourceState) -> list[ResourceState]:
    """Shortest legal transition path from the resource's state to target."""
    if resource.state is target:
        return []
    frontier = deque([(resource.state, [])])
    seen = {resource.state}
    while frontier:
        state, path = frontier.popleft()
        for nxt in sorted(RESOURCE_TRANSITIONS[state], key=lambda s: s.value):
            if nxt in seen:
                continue
            new_path = path + [nxt]
            if nxt is target:
                return new_path
            seen.add(nxt)
            frontier.append((nxt, new_path))
    raise RuntimeError(f"no legal path from {resource.state} to {target}")


def _release_via_legal_path(resource: Resource, tick: int) -> None:
    for state in _legal_path_to(resource, ResourceState.AVAILABLE):
        resource.transition(state, tick)
    resource.assigned_incident_id = None


def reconcile(
    fleet: list[Resource], incidents: dict[str, Incident], tick: int
) -> ReconciliationReport:
    actions: list[RepairAction] = []

    # Direction 1: resources holding dead assignments.
    for resource in sorted(fleet, key=lambda r: r.resource_id):
        incident_id = resource.assigned_incident_id
        if incident_id is None:
            continue
        incident = incidents.get(incident_id)
        if incident is None or not incident.is_active():
            reason = "unknown incident" if incident is None else "incident already terminal"
            _release_via_legal_path(resource, tick)
            actions.append(
                RepairAction(
                    kind="release_orphaned_resource",
                    subject_id=resource.resource_id,
                    detail=f"released from {incident_id}: {reason}",
                )
            )

    # Direction 2: incidents that believe they are assigned but have no unit.
    engaged = {
        r.assigned_incident_id for r in fleet if r.assigned_incident_id is not None
    }
    for incident in sorted(incidents.values(), key=lambda i: i.incident_id):
        if incident.status is IncidentStatus.ASSIGNED and incident.incident_id not in engaged:
            incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, tick)
            actions.append(
                RepairAction(
                    kind="requeue_unattended_incident",
                    subject_id=incident.incident_id,
                    detail="assigned status with no engaged unit",
                )
            )

    return ReconciliationReport(actions=actions)
