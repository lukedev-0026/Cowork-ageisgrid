"""Resource model: vehicles, teams, and their state machine.

A resource is an operational asset that can be dispatched to incidents.
Incorrect resource state is one of the most dangerous failure modes in the
platform — an "available" ambulance that is actually on scene means a missed
response — so transitions are validated centrally.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.facilities import Facilities


class ResourceState(str, Enum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    DISPATCHED = "dispatched"
    TRAVELLING = "travelling"
    ON_SCENE = "on_scene"
    RETURNING = "returning"
    UNAVAILABLE = "unavailable"
    MAINTENANCE = "maintenance"
    OFFLINE = "offline"


# Reservation precedes dispatch so two schedulers cannot grab the same unit.
# There is deliberately no AVAILABLE -> ON_SCENE shortcut: the original
# "co-located fast-track" let units reach a scene with no assignment recorded,
# which broke availability accounting (see INC-2025-11-C).
RESOURCE_TRANSITIONS: dict[ResourceState, frozenset[ResourceState]] = {
    ResourceState.AVAILABLE: frozenset(
        {
            ResourceState.RESERVED,
            ResourceState.UNAVAILABLE,
            ResourceState.MAINTENANCE,
            ResourceState.OFFLINE,
        }
    ),
    ResourceState.RESERVED: frozenset({ResourceState.DISPATCHED, ResourceState.AVAILABLE}),
    ResourceState.DISPATCHED: frozenset({ResourceState.TRAVELLING, ResourceState.AVAILABLE}),
    ResourceState.TRAVELLING: frozenset({ResourceState.ON_SCENE, ResourceState.RETURNING}),
    ResourceState.ON_SCENE: frozenset({ResourceState.RETURNING}),
    ResourceState.RETURNING: frozenset(
        {ResourceState.AVAILABLE, ResourceState.DISPATCHED, ResourceState.MAINTENANCE}
    ),
    ResourceState.UNAVAILABLE: frozenset({ResourceState.AVAILABLE, ResourceState.OFFLINE}),
    ResourceState.MAINTENANCE: frozenset({ResourceState.AVAILABLE, ResourceState.OFFLINE}),
    ResourceState.OFFLINE: frozenset({ResourceState.AVAILABLE}),
}

KIND_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "ambulance": ("ambulance", "medical"),
    "fire_engine": ("fire",),
    "police_car": ("police",),
    "helicopter": ("rescue", "medical", "air"),
    "rescue_team": ("rescue",),
    "hazmat_unit": ("fire", "hazmat"),
    "command_vehicle": ("command",),
}

STATION_FLEET: dict[str, tuple[str, ...]] = {
    "ambulance": ("ambulance",),
    "fire": ("fire_engine", "fire_engine", "hazmat_unit"),
    "police": ("police_car",),
    "rescue": ("rescue_team", "helicopter", "command_vehicle"),
}


class InvalidResourceTransition(Exception):
    pass


@dataclass
class Resource:
    resource_id: str
    kind: str
    home_station_id: str
    home_city_id: str
    region_id: str
    state: ResourceState = ResourceState.AVAILABLE
    current_city_id: str = ""
    assigned_incident_id: str | None = None
    state_history: list[tuple[int, ResourceState]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.kind not in KIND_CAPABILITIES:
            raise ValueError(f"unknown resource kind: {self.kind}")
        if not self.current_city_id:
            self.current_city_id = self.home_city_id
        if not self.state_history:
            self.state_history.append((0, self.state))

    @property
    def capabilities(self) -> tuple[str, ...]:
        return KIND_CAPABILITIES[self.kind]

    def can_serve(self, capability: str) -> bool:
        return capability in self.capabilities

    def is_dispatchable(self) -> bool:
        return self.state is ResourceState.AVAILABLE

    def transition(self, new_state: ResourceState, tick: int) -> None:
        allowed = RESOURCE_TRANSITIONS[self.state]
        if new_state not in allowed:
            raise InvalidResourceTransition(
                f"{self.resource_id}: {self.state.value} -> {new_state.value} is not permitted"
            )
        self.state = new_state
        self.state_history.append((tick, new_state))

    def assign(self, incident_id: str, tick: int) -> None:
        if self.assigned_incident_id is not None:
            raise InvalidResourceTransition(
                f"{self.resource_id} already assigned to {self.assigned_incident_id}"
            )
        self.transition(ResourceState.RESERVED, tick)
        self.assigned_incident_id = incident_id

    def release(self, tick: int) -> None:
        self.assigned_incident_id = None
        if self.state is not ResourceState.AVAILABLE:
            self.transition(ResourceState.AVAILABLE, tick)


def generate_fleet(hub: RngHub, country: Country, facilities: Facilities) -> list[Resource]:
    """One vehicle per station bay, typed by the station's service."""
    rng = hub.stream("resources.fleet")
    fleet: list[Resource] = []
    for station in facilities.stations:
        options = STATION_FLEET[station.kind]
        for bay in range(station.vehicle_bays):
            kind = options[bay % len(options)] if bay > 0 else options[0]
            if station.kind == "rescue" and rng.random() < 0.15:
                kind = "helicopter"
            fleet.append(
                Resource(
                    resource_id=entity_id("RES", station.station_id, bay),
                    kind=kind,
                    home_station_id=station.station_id,
                    home_city_id=station.city_id,
                    region_id=station.region_id,
                )
            )
    return fleet
