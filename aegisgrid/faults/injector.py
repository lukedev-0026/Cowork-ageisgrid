"""Deterministic failure injection.

Reliability claims are worthless untested. A fault plan is generated from a
seed — tower outages, road closures, congestion spikes, vehicle breakdowns —
each with a start and end tick. The injector applies due faults as the clock
advances and reverts them when they expire. Same seed, same faults, same
ticks: a failure scenario that exposed a bug becomes a permanent regression
test.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.comms.network import CommsNetwork
from aegisgrid.core.rng import RngHub
from aegisgrid.resources.model import Resource, ResourceState
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.worldgen.country import Country

FAULT_KINDS = ("tower_outage", "road_closure", "congestion_spike", "vehicle_breakdown")


@dataclass(frozen=True)
class FaultSpec:
    kind: str
    target_id: str
    start_tick: int
    end_tick: int
    magnitude: float = 1.0

    def __post_init__(self) -> None:
        if self.kind not in FAULT_KINDS:
            raise ValueError(f"unknown fault kind: {self.kind}")
        if self.end_tick <= self.start_tick:
            raise ValueError("fault must end after it starts")


def generate_fault_plan(
    hub: RngHub,
    country: Country,
    fleet: list[Resource],
    duration_ticks: int,
    intensity: float = 1.0,
) -> list[FaultSpec]:
    """Deterministic fault schedule over a simulation window."""
    rng = hub.stream("faults.plan")
    plan: list[FaultSpec] = []
    tower_ids = sorted(t.tower_id for t in country.facilities.towers)
    road_ids = sorted(country.roads.segments)
    resource_ids = sorted(r.resource_id for r in fleet)

    def draws(population, rate):
        if not population:
            return []
        # At least one fault per category even on dev-tier worlds, so every
        # failure mode is always exercised.
        count = max(1, round(len(population) * rate * intensity))
        return rng.sample(population, k=min(count, len(population)))

    for tower_id in draws(tower_ids, 0.10):
        start = rng.randrange(0, max(1, duration_ticks - 60))
        plan.append(FaultSpec("tower_outage", tower_id, start, start + rng.randint(30, 240)))
    for road_id in draws(road_ids, 0.03):
        start = rng.randrange(0, max(1, duration_ticks - 30))
        plan.append(FaultSpec("road_closure", road_id, start, start + rng.randint(20, 180)))
    for road_id in draws(road_ids, 0.06):
        start = rng.randrange(0, max(1, duration_ticks - 30))
        plan.append(
            FaultSpec(
                "congestion_spike",
                road_id,
                start,
                start + rng.randint(15, 120),
                magnitude=round(rng.uniform(1.5, 4.0), 2),
            )
        )
    for resource_id in draws(resource_ids, 0.05):
        start = rng.randrange(0, max(1, duration_ticks - 60))
        plan.append(
            FaultSpec("vehicle_breakdown", resource_id, start, start + rng.randint(60, 480))
        )
    plan.sort(key=lambda f: (f.start_tick, f.kind, f.target_id))
    return plan


class FaultInjector:
    def __init__(
        self,
        plan: list[FaultSpec],
        network: CommsNetwork,
        conditions: RoadConditions,
        fleet: list[Resource],
    ) -> None:
        self._plan = plan
        self._network = network
        self._conditions = conditions
        self._fleet = {r.resource_id: r for r in fleet}
        self._active: list[FaultSpec] = []
        self.applied: list[FaultSpec] = []

    def active_faults(self) -> list[FaultSpec]:
        return list(self._active)

    def process_tick(self, tick: int) -> dict[str, int]:
        started = 0
        ended = 0
        for fault in [f for f in self._plan if f.start_tick == tick]:
            self._apply(fault, tick)
            self._active.append(fault)
            self.applied.append(fault)
            started += 1
        for fault in [f for f in self._active if f.end_tick == tick]:
            self._revert(fault, tick)
            self._active.remove(fault)
            ended += 1
        return {"started": started, "ended": ended, "active": len(self._active)}

    def _apply(self, fault: FaultSpec, tick: int) -> None:
        if fault.kind == "tower_outage":
            self._network.fail_tower(fault.target_id)
        elif fault.kind == "road_closure":
            self._conditions.close_road(fault.target_id)
        elif fault.kind == "congestion_spike":
            self._conditions.set_congestion(fault.target_id, fault.magnitude)
        elif fault.kind == "vehicle_breakdown":
            resource = self._fleet[fault.target_id]
            if resource.state is ResourceState.AVAILABLE:
                resource.transition(ResourceState.UNAVAILABLE, tick)

    def _revert(self, fault: FaultSpec, tick: int) -> None:
        if fault.kind == "tower_outage":
            self._network.restore_tower(fault.target_id)
        elif fault.kind == "road_closure":
            self._conditions.reopen_road(fault.target_id)
        elif fault.kind == "congestion_spike":
            self._conditions.set_congestion(fault.target_id, 1.0)
        elif fault.kind == "vehicle_breakdown":
            resource = self._fleet[fault.target_id]
            if resource.state is ResourceState.UNAVAILABLE:
                resource.transition(ResourceState.AVAILABLE, tick)
