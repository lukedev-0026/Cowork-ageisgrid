"""Citizen population model.

Millions of citizens are represented as cohorts (city x age band x risk
level) rather than individual objects. The activity model moves population
between cities over the day: working-age cohorts commute toward regional
capitals during office hours and return home at night. Incident demand reads
the *effective* population, so geography shifts with the clock while the
national total is conserved.

Emergency systems never mutate citizens; they only observe the demand that
citizen activity produces.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.core.clock import SimClock
from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.regions import allocate_exactly

AGE_BANDS = ("child", "adult", "senior")
AGE_WEIGHTS = (0.18, 0.62, 0.20)
RISK_LEVELS = ("standard", "elevated", "vulnerable")

WORK_START_MIN = 8 * 60
WORK_END_MIN = 18 * 60
COMMUTER_SHARE = 0.22  # share of adults who work in the regional capital


@dataclass(frozen=True)
class CitizenCohort:
    cohort_id: str
    city_id: str
    region_id: str
    age_band: str
    risk_level: str
    size: int


def generate_cohorts(hub: RngHub, country: Country) -> list[CitizenCohort]:
    rng = hub.stream("citizens.cohorts")
    cohorts: list[CitizenCohort] = []
    for city in country.cities():
        age_sizes = allocate_exactly(city.population, list(AGE_WEIGHTS))
        for age_band, age_size in zip(AGE_BANDS, age_sizes):
            risk_weights = [0.78, 0.16, 0.06]
            if age_band == "senior":
                risk_weights = [0.45, 0.30, 0.25]
            jitter = [max(0.01, w + rng.uniform(-0.03, 0.03)) for w in risk_weights]
            risk_sizes = allocate_exactly(age_size, jitter)
            for risk_level, size in zip(RISK_LEVELS, risk_sizes):
                cohorts.append(
                    CitizenCohort(
                        cohort_id=entity_id("COH", city.city_id, age_band, risk_level),
                        city_id=city.city_id,
                        region_id=city.region_id,
                        age_band=age_band,
                        risk_level=risk_level,
                        size=size,
                    )
                )
    return cohorts


class ActivityModel:
    """Derives the effective per-city population for a simulated instant."""

    def __init__(self, country: Country, cohorts: list[CitizenCohort]) -> None:
        self._home_population: dict[str, int] = {}
        for cohort in cohorts:
            self._home_population[cohort.city_id] = (
                self._home_population.get(cohort.city_id, 0) + cohort.size
            )
        self._capital_of_region: dict[str, str] = {}
        self._commuters_out: dict[str, int] = {}
        for region in country.regions:
            capital = max(region.cities, key=lambda c: (c.population, c.city_id))
            self._capital_of_region[region.region_id] = capital.city_id
        adults_by_city = {}
        for cohort in cohorts:
            if cohort.age_band == "adult":
                adults_by_city[cohort.city_id] = adults_by_city.get(cohort.city_id, 0) + cohort.size
        for city in country.cities():
            capital_id = self._capital_of_region[city.region_id]
            if city.city_id != capital_id:
                self._commuters_out[city.city_id] = int(
                    adults_by_city.get(city.city_id, 0) * COMMUTER_SHARE
                )
        self._city_region = {c.city_id: c.region_id for c in country.cities()}

    def is_work_hours(self, clock: SimClock) -> bool:
        return WORK_START_MIN <= clock.minute_of_day() < WORK_END_MIN

    def effective_population(self, city_id: str, clock: SimClock) -> int:
        base = self._home_population.get(city_id, 0)
        if not self.is_work_hours(clock):
            return base
        outflow = self._commuters_out.get(city_id, 0)
        inflow = 0
        capital_id = self._capital_of_region.get(self._city_region.get(city_id, ""), None)
        if capital_id == city_id:
            inflow = sum(
                commuters
                for source, commuters in self._commuters_out.items()
                if self._city_region[source] == self._city_region[city_id]
            )
        return base - outflow + inflow

    def total_population(self, clock: SimClock) -> int:
        return sum(self.effective_population(city_id, clock) for city_id in self._home_population)
