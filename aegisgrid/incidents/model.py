"""Incident model and lifecycle.

An incident is an emergency situation requiring response. Its lifecycle is a
strict state machine; every transition outside the allowed map is a platform
defect, so :meth:`Incident.transition` raises rather than silently accepting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum


class Severity(IntEnum):
    LOW = 1
    MODERATE = 2
    HIGH = 3
    CRITICAL = 4
    CATASTROPHIC = 5


class Category(str, Enum):
    MEDICAL = "medical"
    FIRE = "fire"
    PUBLIC_SAFETY = "public_safety"
    DISASTER = "disaster"


class IncidentStatus(str, Enum):
    CREATED = "created"
    AWAITING_ASSIGNMENT = "awaiting_assignment"
    ASSIGNED = "assigned"
    RESPONDING = "responding"
    IN_PROGRESS = "in_progress"
    ESCALATED = "escalated"
    CONTAINED = "contained"
    RESOLVED = "resolved"
    CLOSED = "closed"


VALID_TRANSITIONS: dict[IncidentStatus, frozenset[IncidentStatus]] = {
    IncidentStatus.CREATED: frozenset({IncidentStatus.AWAITING_ASSIGNMENT}),
    IncidentStatus.AWAITING_ASSIGNMENT: frozenset(
        {IncidentStatus.ASSIGNED, IncidentStatus.ESCALATED}
    ),
    IncidentStatus.ASSIGNED: frozenset(
        {IncidentStatus.RESPONDING, IncidentStatus.AWAITING_ASSIGNMENT, IncidentStatus.ESCALATED}
    ),
    IncidentStatus.RESPONDING: frozenset({IncidentStatus.IN_PROGRESS, IncidentStatus.ESCALATED}),
    IncidentStatus.IN_PROGRESS: frozenset({IncidentStatus.CONTAINED, IncidentStatus.ESCALATED}),
    IncidentStatus.ESCALATED: frozenset(
        {IncidentStatus.AWAITING_ASSIGNMENT, IncidentStatus.ASSIGNED, IncidentStatus.IN_PROGRESS}
    ),
    IncidentStatus.CONTAINED: frozenset({IncidentStatus.RESOLVED}),
    IncidentStatus.RESOLVED: frozenset({IncidentStatus.CLOSED}),
    IncidentStatus.CLOSED: frozenset(),
}

# Response deadline by severity, in simulated minutes from creation.
SLA_MINUTES: dict[Severity, int] = {
    Severity.LOW: 60,
    Severity.MODERATE: 40,
    Severity.HIGH: 20,
    Severity.CRITICAL: 12,
    Severity.CATASTROPHIC: 8,
}

SUBTYPES: dict[Category, tuple[str, ...]] = {
    Category.MEDICAL: ("cardiac_arrest", "stroke", "trauma", "respiratory", "critical_transport"),
    Category.FIRE: ("residential_fire", "industrial_fire", "vehicle_fire", "wildfire", "hazmat"),
    Category.PUBLIC_SAFETY: (
        "road_accident",
        "road_closure",
        "infrastructure_failure",
        "crowd_event",
        "security_alert",
    ),
    Category.DISASTER: ("flooding", "storm_damage", "earthquake", "evacuation"),
}

REQUIRED_CAPABILITY: dict[Category, str] = {
    Category.MEDICAL: "ambulance",
    Category.FIRE: "fire",
    Category.PUBLIC_SAFETY: "police",
    Category.DISASTER: "rescue",
}


class InvalidTransition(Exception):
    pass


@dataclass
class Incident:
    incident_id: str
    created_tick: int
    city_id: str
    region_id: str
    category: Category
    subtype: str
    severity: Severity
    status: IncidentStatus = IncidentStatus.CREATED
    escalation_level: int = 0
    required_capability: str = ""
    demand_units: int = 1
    history: list[tuple[int, IncidentStatus]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.required_capability:
            self.required_capability = REQUIRED_CAPABILITY[self.category]
        if self.demand_units < 1:
            raise ValueError("an incident demands at least one unit")
        if not self.history:
            self.history.append((self.created_tick, self.status))

    @property
    def sla_minutes(self) -> int:
        return SLA_MINUTES[self.severity]

    @property
    def deadline_tick(self) -> int:
        return self.created_tick + self.sla_minutes

    def is_active(self) -> bool:
        return self.status not in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED)

    def transition(self, new_status: IncidentStatus, tick: int) -> None:
        allowed = VALID_TRANSITIONS[self.status]
        if new_status not in allowed:
            raise InvalidTransition(
                f"{self.incident_id}: {self.status.value} -> {new_status.value} is not permitted"
            )
        if self.history and tick < self.history[-1][0]:
            raise InvalidTransition(
                f"{self.incident_id}: transition tick {tick} precedes last history entry"
            )
        self.status = new_status
        self.history.append((tick, new_status))

    def escalate(self, tick: int) -> None:
        self.transition(IncidentStatus.ESCALATED, tick)
        self.escalation_level += 1
        # Escalation widens the response: one extra unit per level.
        self.demand_units += 1
