"""Hospital capacity management.

Hospitals are constrained destinations: an ambulance needs somewhere that
can actually take its patient. The board tracks emergency and ICU occupancy
against physical capacity, journals every admission and discharge, and
answers the dispatcher's question — "nearest hospital that will accept a
patient of this severity" — deterministically.

Invariant: occupancy can never exceed physical capacity. An admit that
would breach it raises; callers route to the next hospital instead.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.events.journal import EventJournal
from aegisgrid.incidents.model import Severity
from aegisgrid.worldgen.facilities import Facilities, Hospital


class OverCapacity(Exception):
    pass


@dataclass
class _Ward:
    hospital: Hospital
    emergency_occupied: int = 0
    icu_occupied: int = 0


class HospitalBoard:
    def __init__(self, facilities: Facilities, journal: EventJournal | None = None) -> None:
        self._wards = {h.hospital_id: _Ward(h) for h in facilities.hospitals}
        self._journal = journal

    def _ward(self, hospital_id: str) -> _Ward:
        ward = self._wards.get(hospital_id)
        if ward is None:
            raise KeyError(f"unknown hospital: {hospital_id}")
        return ward

    # -- queries -----------------------------------------------------------

    def free_emergency_beds(self, hospital_id: str) -> int:
        ward = self._ward(hospital_id)
        return ward.hospital.emergency_beds - ward.emergency_occupied

    def free_icu_beds(self, hospital_id: str) -> int:
        ward = self._ward(hospital_id)
        return ward.hospital.icu_beds - ward.icu_occupied

    def needs_icu(self, severity: Severity) -> bool:
        return severity >= Severity.CRITICAL

    def can_accept(self, hospital_id: str, severity: Severity) -> bool:
        if self.free_emergency_beds(hospital_id) < 1:
            return False
        if self.needs_icu(severity) and self.free_icu_beds(hospital_id) < 1:
            return False
        return True

    def occupancy_report(self) -> dict[str, dict]:
        return {
            hid: {
                "emergency": f"{w.emergency_occupied}/{w.hospital.emergency_beds}",
                "icu": f"{w.icu_occupied}/{w.hospital.icu_beds}",
            }
            for hid, w in sorted(self._wards.items())
        }

    # -- mutation ------------------------------------------------------------

    def admit(self, hospital_id: str, incident_id: str, severity: Severity, tick: int) -> None:
        ward = self._ward(hospital_id)
        if not self.can_accept(hospital_id, severity):
            raise OverCapacity(
                f"{hospital_id} cannot accept severity-{int(severity)} patient: "
                f"{self.free_emergency_beds(hospital_id)} ER beds, "
                f"{self.free_icu_beds(hospital_id)} ICU beds free"
            )
        ward.emergency_occupied += 1
        if self.needs_icu(severity):
            ward.icu_occupied += 1
        if self._journal is not None:
            self._journal.append(
                tick=tick,
                origin="hospital",
                event_type="hospital_admission",
                payload={"hospital_id": hospital_id, "severity": int(severity)},
                correlation_id=incident_id,
            )

    def discharge(self, hospital_id: str, incident_id: str, severity: Severity, tick: int) -> None:
        ward = self._ward(hospital_id)
        if ward.emergency_occupied < 1:
            raise ValueError(f"{hospital_id} has no patients to discharge")
        ward.emergency_occupied -= 1
        if self.needs_icu(severity) and ward.icu_occupied > 0:
            ward.icu_occupied -= 1
        if self._journal is not None:
            self._journal.append(
                tick=tick,
                origin="hospital",
                event_type="hospital_discharge",
                payload={"hospital_id": hospital_id, "severity": int(severity)},
                correlation_id=incident_id,
            )

    # -- dispatch support ------------------------------------------------------

    def nearest_accepting(
        self, from_city: str, severity: Severity, router
    ) -> tuple[str, float] | None:
        """(hospital_id, travel_minutes) of the closest accepting hospital."""
        accepting = [
            ward.hospital
            for ward in self._wards.values()
            if self.can_accept(ward.hospital.hospital_id, severity)
        ]
        if not accepting:
            return None
        times = router.times_from(from_city, {h.city_id for h in accepting})
        reachable = [
            (times[h.city_id], h.hospital_id)
            for h in accepting
            if h.city_id in times
        ]
        if not reachable:
            return None
        minutes, hospital_id = min(reachable)
        return hospital_id, minutes
