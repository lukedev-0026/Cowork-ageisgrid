"""Resource state consistency auditing.

INC-2025-11-C: ambulances appeared on scene with no recorded assignment, so
availability dashboards over-counted dispatchable units for most of a shift.
The auditor walks the fleet and reports every state/assignment combination
that violates the operational invariants. It is run by tests, by recovery,
and (later) by the admin tooling.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.resources.model import Resource, ResourceState

ENGAGED_STATES = frozenset(
    {
        ResourceState.RESERVED,
        ResourceState.DISPATCHED,
        ResourceState.TRAVELLING,
        ResourceState.ON_SCENE,
    }
)


@dataclass(frozen=True)
class StateViolation:
    resource_id: str
    state: ResourceState
    assigned_incident_id: str | None
    reason: str


def find_state_inconsistencies(resources: list[Resource]) -> list[StateViolation]:
    violations: list[StateViolation] = []
    for resource in resources:
        if resource.state in ENGAGED_STATES and resource.assigned_incident_id is None:
            violations.append(
                StateViolation(
                    resource.resource_id,
                    resource.state,
                    None,
                    "engaged state without an assignment",
                )
            )
        if resource.state is ResourceState.AVAILABLE and resource.assigned_incident_id is not None:
            violations.append(
                StateViolation(
                    resource.resource_id,
                    resource.state,
                    resource.assigned_incident_id,
                    "available but still holds an assignment",
                )
            )
        if (
            resource.state in (ResourceState.OFFLINE, ResourceState.MAINTENANCE)
            and resource.assigned_incident_id is not None
        ):
            violations.append(
                StateViolation(
                    resource.resource_id,
                    resource.state,
                    resource.assigned_incident_id,
                    "out-of-service unit holds an assignment",
                )
            )
    return violations
