"""Dispatch engine.

Given an incident, choose which available units respond. Version one is
deliberately simple: filter by capability and availability, rank by travel
time from the unit's current city, take as many as the incident demands.
Optimisation can come later; what matters now is that decisions are correct,
explainable, and deterministic for identical inputs.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.dispatch.leases import LeaseRegistry
from aegisgrid.incidents.model import Incident, IncidentStatus
from aegisgrid.resources.model import Resource, ResourceState
from aegisgrid.routing.router import Router


@dataclass(frozen=True)
class DispatchDecision:
    incident_id: str
    resource_ids: tuple[str, ...]
    eta_minutes: float
    tick: int
    shortfall: int  # demanded units we could not provide


class DispatchEngine:
    def __init__(
        self,
        fleet: list[Resource],
        router: Router,
        leases: LeaseRegistry | None = None,
    ) -> None:
        self._fleet = fleet
        self._router = router
        # Safety is not optional: every engine gets a lease registry even in
        # single-threaded use, so concurrent callers can never race a unit.
        self._leases = leases if leases is not None else LeaseRegistry()

    def candidates_for(self, incident: Incident) -> list[Resource]:
        return [
            r
            for r in self._fleet
            if r.is_dispatchable() and r.can_serve(incident.required_capability)
        ]

    def dispatch(self, incident: Incident, tick: int) -> DispatchDecision | None:
        """Assign up to ``demand_units`` nearest capable units. None if nobody can go."""
        if incident.status is not IncidentStatus.AWAITING_ASSIGNMENT:
            raise ValueError(f"{incident.incident_id} is not awaiting assignment")
        candidates = self.candidates_for(incident)
        # One traversal from the incident city answers every candidate; the
        # road graph is undirected so incident->unit equals unit->incident.
        times = self._router.times_from(
            incident.city_id, {r.current_city_id for r in candidates}
        )
        ranked: list[tuple[float, str, Resource]] = [
            (times[r.current_city_id], r.resource_id, r)
            for r in candidates
            if r.current_city_id in times  # unreachable cities are absent
        ]
        if not ranked:
            return None
        ranked.sort(key=lambda item: (item[0], item[1]))

        # Claim units one by one under per-resource leases. A failed claim
        # means another worker got there first; fall through to the next
        # candidate instead of fighting over the unit.
        chosen: list[tuple[float, str, Resource]] = []
        for minutes, resource_id, resource in ranked:
            if len(chosen) >= incident.demand_units:
                break
            if not self._leases.try_acquire(resource_id, incident.incident_id):
                continue
            if not resource.is_dispatchable():
                # State changed between ranking and lease acquisition.
                self._leases.release(resource_id, incident.incident_id)
                continue
            chosen.append((minutes, resource_id, resource))
        if not chosen:
            return None

        try:
            for _, _, resource in chosen:
                resource.assign(incident.incident_id, tick)
                resource.transition(ResourceState.DISPATCHED, tick)
            incident.transition(IncidentStatus.ASSIGNED, tick)
        finally:
            for _, resource_id, _ in chosen:
                self._leases.release(resource_id, incident.incident_id)
        return DispatchDecision(
            incident_id=incident.incident_id,
            resource_ids=tuple(r.resource_id for _, _, r in chosen),
            eta_minutes=max(minutes for minutes, _, _ in chosen),
            tick=tick,
            shortfall=max(0, incident.demand_units - len(chosen)),
        )

    @staticmethod
    def queue_order(incidents: list[Incident]) -> list[Incident]:
        """Severity first, then earliest deadline, then id.

        The queue was originally worked in arrival order; under unit
        scarcity a burst of minor incidents drained the fleet and critical
        cases missed their SLA (INC-2025-12-A). Input order must never
        influence the outcome.
        """
        return sorted(
            incidents,
            key=lambda i: (-int(i.severity), i.deadline_tick, i.incident_id),
        )

    def dispatch_pending(self, incidents: list[Incident], tick: int) -> list[DispatchDecision]:
        """Work through the queue in priority order."""
        decisions: list[DispatchDecision] = []
        for incident in self.queue_order(incidents):
            if incident.status is IncidentStatus.AWAITING_ASSIGNMENT:
                decision = self.dispatch(incident, tick)
                if decision is not None:
                    decisions.append(decision)
        return decisions
