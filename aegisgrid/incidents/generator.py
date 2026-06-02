"""Incident generation.

Demand is driven by city population and time of day. Each simulated minute,
every city draws from a Poisson process whose rate scales with population;
the category mix shifts by hour (rush-hour accidents, night-time medical and
fire bias). Severities follow a heavy-tailed distribution: most incidents are
minor, catastrophic ones are rare.
"""

from __future__ import annotations

import hashlib
import math

from aegisgrid.core.clock import SimClock
from aegisgrid.core.ids import SequentialAllocator
from aegisgrid.core.rng import RngHub
from aegisgrid.incidents.model import SUBTYPES, Category, Incident, IncidentStatus, Severity
from aegisgrid.worldgen.country import Country

SEVERITY_WEIGHTS = {
    Severity.LOW: 55,
    Severity.MODERATE: 25,
    Severity.HIGH: 12,
    Severity.CRITICAL: 6,
    Severity.CATASTROPHIC: 2,
}

BASE_RATE_PER_100K_PER_HOUR = 0.9


def incident_stream_digest(incidents) -> str:
    """Canonical fingerprint of a generated incident stream.

    Used by the determinism harness and by replay verification to compare
    incident streams across processes and machines.
    """
    hasher = hashlib.sha256()
    for incident in incidents:
        record = (
            f"{incident.incident_id}|{incident.created_tick}|{incident.city_id}|"
            f"{incident.category.value}|{incident.subtype}|{int(incident.severity)}"
        )
        hasher.update(record.encode("utf-8"))
    return hasher.hexdigest()


def poisson_draw(rng, lam: float) -> int:
    """Deterministic Poisson sample (Knuth's algorithm)."""
    if lam <= 0:
        return 0
    threshold = math.exp(-lam)
    count = 0
    product = rng.random()
    while product > threshold:
        count += 1
        product *= rng.random()
    return count


class IncidentGenerator:
    def __init__(self, country: Country, hub: RngHub, activity=None) -> None:
        self._rng = hub.stream("incidents.generator")
        self._alloc = SequentialAllocator("INC")
        self._cities = {c.city_id: c for c in country.cities()}
        # Iteration order must be independent of the process hash seed:
        # generating from a set of city ids made incident order (and therefore
        # every downstream RNG draw) differ between processes, which broke
        # cross-process replay comparison. Sort once, iterate the list.
        self._city_ids = sorted(self._cities)
        self._activity = activity

    def category_weights(self, clock: SimClock) -> dict[Category, float]:
        minute = clock.minute_of_day()
        rush_hour = 7 * 60 <= minute < 9 * 60 or 16 * 60 <= minute < 18 * 60
        weights = {
            Category.MEDICAL: 0.42,
            Category.FIRE: 0.18,
            Category.PUBLIC_SAFETY: 0.32,
            Category.DISASTER: 0.08,
        }
        if rush_hour:
            weights[Category.PUBLIC_SAFETY] *= 1.8
        if clock.is_night():
            weights[Category.MEDICAL] *= 1.3
            weights[Category.FIRE] *= 1.2
            weights[Category.PUBLIC_SAFETY] *= 0.5
        return weights

    def generate_tick(self, clock: SimClock) -> list[Incident]:
        """Generate all incidents for the current simulated minute."""
        activity = 0.55 if clock.is_night() else 1.0
        weights = self.category_weights(clock)
        categories = list(weights)
        category_w = [weights[c] for c in categories]
        incidents: list[Incident] = []
        for city_id in self._city_ids:
            city = self._cities[city_id]
            if self._activity is not None:
                population = self._activity.effective_population(city_id, clock)
            else:
                population = city.population
            lam = (population / 100_000.0) * BASE_RATE_PER_100K_PER_HOUR / 60.0 * activity
            for _ in range(poisson_draw(self._rng, lam)):
                category = self._rng.choices(categories, weights=category_w, k=1)[0]
                severity = self._rng.choices(
                    list(SEVERITY_WEIGHTS), weights=list(SEVERITY_WEIGHTS.values()), k=1
                )[0]
                incident = Incident(
                    incident_id=self._alloc.allocate(),
                    created_tick=clock.tick,
                    city_id=city.city_id,
                    region_id=city.region_id,
                    category=category,
                    subtype=self._rng.choice(SUBTYPES[category]),
                    severity=severity,
                    demand_units=1 if severity < Severity.CRITICAL else 2,
                )
                incident.transition(IncidentStatus.AWAITING_ASSIGNMENT, clock.tick)
                incidents.append(incident)
        return incidents

    def generate_window(self, clock: SimClock, minutes: int) -> list[Incident]:
        """Advance the clock minute by minute, collecting generated incidents."""
        collected: list[Incident] = []
        for _ in range(minutes):
            collected.extend(self.generate_tick(clock))
            clock.advance(1)
        return collected
