"""End-to-end simulation runner.

Ties every subsystem together into a single deterministic loop: citizens
drive incident demand, the scheduler dispatches the fleet over live road
conditions, severe medical patients are admitted to the nearest accepting
hospital, faults strike and heal, and every action lands in the journal.
The runner maintains a live projection as it goes; at the end of a run the
journal must rebuild to exactly the live state — the platform's core
invariant, checked on every load test.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aegisgrid.comms.network import CommsNetwork
from aegisgrid.core.clock import SimClock
from aegisgrid.core.config import PlatformConfig
from aegisgrid.core.rng import RngHub
from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.dispatch.scheduler import DispatchScheduler
from aegisgrid.events.journal import EventJournal
from aegisgrid.faults.injector import FaultInjector, generate_fault_plan
from aegisgrid.hospitals.board import HospitalBoard
from aegisgrid.incidents.generator import IncidentGenerator
from aegisgrid.incidents.model import Category, Incident, IncidentStatus, Severity
from aegisgrid.projections.state import OperationalProjection
from aegisgrid.recovery.replay import ReplayEngine
from aegisgrid.resources.model import ResourceState, generate_fleet
from aegisgrid.routing.cache import CachingRouter
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.country import Country


@dataclass
class SimulationReport:
    minutes: int
    incidents_created: int = 0
    incidents_dispatched: int = 0
    incidents_resolved: int = 0
    incidents_unserved: int = 0
    sla_met: int = 0
    sla_missed: int = 0
    hospital_admissions: int = 0
    faults_applied: int = 0
    worker_errors: int = 0
    live_digest: str = ""
    replay_digest: str = ""

    @property
    def replay_consistent(self) -> bool:
        return self.live_digest == self.replay_digest


@dataclass
class _ActiveResponse:
    incident: Incident
    resource_ids: list[str]
    complete_at: int
    eta_minutes: float


class SimulationRunner:
    def __init__(self, config: PlatformConfig, with_faults: bool = False) -> None:
        self.config = config
        hub = RngHub(config.seed)
        self.country = Country.generate(config.seed, config.world_tier)
        self.fleet = generate_fleet(hub, self.country, self.country.facilities)
        self.conditions = RoadConditions(self.country.roads)
        self.router = CachingRouter(
            Router(self.country.roads, self.conditions),
            max_entries=config.route_cache_entries,
        )
        self.engine = DispatchEngine(self.fleet, self.router)
        self.scheduler = DispatchScheduler(self.engine, worker_count=config.dispatch_workers)
        self.generator = IncidentGenerator(self.country, hub)
        self.journal = EventJournal()
        self.projection = OperationalProjection()
        self.hospitals = HospitalBoard(self.country.facilities, journal=None)
        self.network = CommsNetwork(self.country.facilities)
        self.clock = SimClock()
        self._fleet_by_id = {r.resource_id: r for r in self.fleet}
        self._station_by_resource = {r.resource_id: r.home_station_id for r in self.fleet}
        self._open: dict[str, Incident] = {}
        self._responses: list[_ActiveResponse] = []
        self._injector: FaultInjector | None = None
        if with_faults:
            plan = generate_fault_plan(hub, self.country, self.fleet, duration_ticks=24 * 60)
            self._injector = FaultInjector(plan, self.network, self.conditions, self.fleet)

    # -- event emission --------------------------------------------------------

    def _emit(self, origin: str, event_type: str, payload: dict, correlation: str) -> None:
        event = self.journal.append(
            tick=self.clock.tick,
            origin=origin,
            event_type=event_type,
            payload=payload,
            correlation_id=correlation,
        )
        self.projection.apply(event)

    def _emit_status(self, incident: Incident) -> None:
        self._emit(
            "incidents",
            "incident_status_changed",
            {"incident_id": incident.incident_id, "status": incident.status.value},
            incident.incident_id,
        )

    # -- simulation loop --------------------------------------------------------

    def run(self, minutes: int) -> SimulationReport:
        report = SimulationReport(minutes=minutes)
        for _ in range(minutes):
            tick = self.clock.tick
            if self._injector is not None:
                stats = self._injector.process_tick(tick)
                report.faults_applied += stats["started"]

            for incident in self.generator.generate_tick(self.clock):
                self._open[incident.incident_id] = incident
                report.incidents_created += 1
                self._emit(
                    "incidents",
                    "incident_created",
                    {
                        "incident_id": incident.incident_id,
                        "severity": int(incident.severity),
                        "city_id": incident.city_id,
                        "escalation_level": incident.escalation_level,
                    },
                    incident.incident_id,
                )

            pending = [
                i for i in self._open.values()
                if i.status is IncidentStatus.AWAITING_ASSIGNMENT
            ]
            if pending:
                decisions, errors = self.scheduler.run(pending, tick)
                report.worker_errors += len(errors)
                for decision in decisions:
                    incident = self._open[decision.incident_id]
                    report.incidents_dispatched += 1
                    if tick <= incident.deadline_tick:
                        report.sla_met += 1
                    else:
                        report.sla_missed += 1
                    for resource_id in decision.resource_ids:
                        self._emit(
                            "dispatch",
                            "resource_assigned",
                            {
                                "incident_id": incident.incident_id,
                                "resource_id": resource_id,
                                "station_id": self._station_by_resource[resource_id],
                            },
                            incident.incident_id,
                        )
                    service = 20 + int(incident.severity) * 10
                    self._responses.append(
                        _ActiveResponse(
                            incident=incident,
                            resource_ids=list(decision.resource_ids),
                            complete_at=tick + math.ceil(decision.eta_minutes) + service,
                            eta_minutes=decision.eta_minutes,
                        )
                    )

            for response in [r for r in self._responses if r.complete_at <= tick]:
                self._complete(response, report)
                self._responses.remove(response)

            self.clock.advance(1)

        report.incidents_unserved = sum(
            1 for i in self._open.values() if i.status is IncidentStatus.AWAITING_ASSIGNMENT
        )
        report.live_digest = self.projection.state_digest()
        report.replay_digest = ReplayEngine(self.journal).rebuild_full().state_digest()
        return report

    def _complete(self, response: _ActiveResponse, report: SimulationReport) -> None:
        incident = response.incident
        tick = self.clock.tick
        for status in (
            IncidentStatus.RESPONDING,
            IncidentStatus.IN_PROGRESS,
            IncidentStatus.CONTAINED,
            IncidentStatus.RESOLVED,
        ):
            incident.transition(status, tick)
        self._emit_status(incident)

        if incident.category is Category.MEDICAL and incident.severity >= Severity.HIGH:
            destination = self.hospitals.nearest_accepting(
                incident.city_id, incident.severity, self.router
            )
            if destination is not None:
                hospital_id, _ = destination
                self.hospitals.admit(hospital_id, incident.incident_id, incident.severity, tick)
                report.hospital_admissions += 1
                self._emit(
                    "hospital",
                    "hospital_admission",
                    {"hospital_id": hospital_id, "severity": int(incident.severity)},
                    incident.incident_id,
                )

        for resource_id in response.resource_ids:
            resource = self._fleet_by_id[resource_id]
            resource.transition(ResourceState.TRAVELLING, tick)
            resource.transition(ResourceState.RETURNING, tick)
            resource.release(tick)
            self._emit(
                "dispatch",
                "resource_state_changed",
                {"resource_id": resource_id, "state": "available"},
                incident.incident_id,
            )
        report.incidents_resolved += 1
        del self._open[incident.incident_id]
