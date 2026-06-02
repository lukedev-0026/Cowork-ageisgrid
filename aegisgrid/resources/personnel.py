"""Personnel: the humans behind the vehicles.

A vehicle without a crew is not dispatchable, so station readiness depends on
who is on duty right now. Personnel work one of three fixed shifts. Roles are
determined by the station's service; skill level and certifications add a
quality dimension used later by the dispatcher.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from aegisgrid.core.clock import SimClock
from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub
from aegisgrid.worldgen.facilities import EmergencyStation, Facilities


class Shift(str, Enum):
    EARLY = "early"  # 06:00 - 14:00
    LATE = "late"  # 14:00 - 22:00
    NIGHT = "night"  # 22:00 - 06:00

SHIFT_WINDOWS: dict[Shift, tuple[int, int]] = {
    Shift.EARLY: (6 * 60, 14 * 60),
    Shift.LATE: (14 * 60, 22 * 60),
    Shift.NIGHT: (22 * 60, 6 * 60),
}

ROLES_BY_STATION: dict[str, tuple[str, ...]] = {
    "ambulance": ("paramedic", "paramedic", "doctor"),
    "fire": ("firefighter", "firefighter", "firefighter", "fire_officer"),
    "police": ("police_officer", "police_officer", "sergeant"),
    "rescue": ("rescue_specialist", "pilot", "coordinator"),
}

CREW_SIZE: dict[str, int] = {
    "ambulance": 2,
    "fire_engine": 4,
    "police_car": 2,
    "helicopter": 2,
    "rescue_team": 3,
    "hazmat_unit": 3,
    "command_vehicle": 2,
}

CERTIFICATIONS = ("als", "hazmat", "swift_water", "high_angle", "k9", "negotiation")


@dataclass(frozen=True)
class Personnel:
    person_id: str
    role: str
    station_id: str
    region_id: str
    shift: Shift
    skill_level: int
    certifications: tuple[str, ...]

    def on_duty(self, clock: SimClock) -> bool:
        start, end = SHIFT_WINDOWS[self.shift]
        minute = clock.minute_of_day()
        if start < end:
            return start <= minute < end
        # Window wraps midnight (night shift): on duty from start until 24:00
        # and again from 00:00 until end. The non-wrapping comparison left the
        # whole country unstaffed between 22:00 and 06:00 (INC-2025-11-D).
        return minute >= start or minute < end


def generate_personnel(hub: RngHub, facilities: Facilities) -> list[Personnel]:
    rng = hub.stream("resources.personnel")
    roster: list[Personnel] = []
    shifts = (Shift.EARLY, Shift.LATE, Shift.NIGHT)
    for station in facilities.stations:
        roles = ROLES_BY_STATION[station.kind]
        for slot in range(station.personnel_capacity):
            certs = tuple(sorted(rng.sample(CERTIFICATIONS, k=rng.randint(0, 2))))
            roster.append(
                Personnel(
                    person_id=entity_id("PER", station.station_id, slot),
                    role=roles[slot % len(roles)],
                    station_id=station.station_id,
                    region_id=station.region_id,
                    shift=shifts[slot % len(shifts)],
                    skill_level=rng.randint(1, 5),
                    certifications=certs,
                )
            )
    return roster


def on_duty_count(roster: list[Personnel], station_id: str, clock: SimClock) -> int:
    return sum(1 for p in roster if p.station_id == station_id and p.on_duty(clock))


def station_readiness(
    station: EmergencyStation,
    fleet_kinds: list[str],
    roster: list[Personnel],
    clock: SimClock,
) -> float:
    """Fraction of the station's fleet that can be crewed right now, 0.0-1.0."""
    required = sum(CREW_SIZE[kind] for kind in fleet_kinds)
    if required == 0:
        return 1.0
    available = on_duty_count(roster, station.station_id, clock)
    return min(1.0, available / required)
