"""Simulation clock.

AegisGrid never reads wall-clock time. All temporal behaviour is driven by a
tick-based simulation clock so that runs are reproducible. One tick represents
one simulated minute. The epoch is fixed so timestamps render identically on
every machine.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

SIM_EPOCH = datetime(2025, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
MINUTES_PER_DAY = 24 * 60


class SimClock:
    """Monotonic minute-resolution simulation clock."""

    def __init__(self, start_tick: int = 0) -> None:
        if start_tick < 0:
            raise ValueError("start tick must be >= 0")
        self._tick = start_tick

    @property
    def tick(self) -> int:
        return self._tick

    def advance(self, minutes: int = 1) -> int:
        """Advance the clock and return the new tick."""
        if minutes <= 0:
            raise ValueError("clock can only move forward")
        self._tick += minutes
        return self._tick

    def timestamp(self) -> datetime:
        """The current simulated instant as an aware UTC datetime."""
        return SIM_EPOCH + timedelta(minutes=self._tick)

    def minute_of_day(self) -> int:
        return self._tick % MINUTES_PER_DAY

    def day(self) -> int:
        return self._tick // MINUTES_PER_DAY

    def is_night(self) -> bool:
        """Night spans 22:00–06:00; incident mix shifts during this window."""
        minute = self.minute_of_day()
        return minute >= 22 * 60 or minute < 6 * 60
