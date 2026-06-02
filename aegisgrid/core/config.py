"""Platform configuration with validation.

INC-2026-05-B: a deployment shipped ``retry_schedule: [0, 0, 0, 0, 0]`` —
five immediate retries, no spacing. Under a regional outage that recreated
the February retry storm in miniature, on a code path we had already
"fixed". The configuration system accepted it without complaint because
there was no configuration system, just a dict.

Configuration is now a frozen dataclass validated on construction.
Validation collects *every* violation rather than stopping at the first, so
one bad deploy file produces one complete error report.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path

from aegisgrid.worldgen import spec as world_spec

WORLD_TIERS = {"dev": world_spec.DEV, "integration": world_spec.INTEGRATION,
               "national": world_spec.NATIONAL}

MAX_DISPATCH_WORKERS = 64
MAX_RETRY_DELAY_TICKS = 240
MAX_RETRY_ATTEMPTS = 10


class ConfigError(Exception):
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("; ".join(problems))


@dataclass(frozen=True)
class PlatformConfig:
    seed: int = 2025
    world: str = "dev"
    dispatch_workers: int = 4
    route_cache_entries: int = 10_000
    retry_schedule: tuple[int, ...] = (1, 2, 4, 8, 16)
    histogram_window: int = 4096
    checkpoint_every_events: int = 5_000

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            problems.append("seed must be an integer")
        if self.world not in WORLD_TIERS:
            problems.append(f"world must be one of {sorted(WORLD_TIERS)}, got {self.world!r}")
        if not 1 <= self.dispatch_workers <= MAX_DISPATCH_WORKERS:
            problems.append(
                f"dispatch_workers must be in [1, {MAX_DISPATCH_WORKERS}], "
                f"got {self.dispatch_workers}"
            )
        if self.route_cache_entries < 1:
            problems.append("route_cache_entries must be >= 1")
        problems.extend(self._validate_retry_schedule())
        if self.histogram_window < 64:
            problems.append("histogram_window must be >= 64")
        if self.checkpoint_every_events < 100:
            problems.append("checkpoint_every_events must be >= 100")
        if problems:
            raise ConfigError(problems)

    def _validate_retry_schedule(self) -> list[str]:
        problems = []
        schedule = self.retry_schedule
        if len(schedule) == 0:
            problems.append("retry_schedule must not be empty")
            return problems
        if len(schedule) > MAX_RETRY_ATTEMPTS:
            problems.append(f"retry_schedule allows at most {MAX_RETRY_ATTEMPTS} attempts")
        if any(delay < 1 for delay in schedule):
            # The INC-2026-05-B failure mode: zero-tick delays are immediate
            # retries, which is the storm we already fixed once.
            problems.append("retry delays must be >= 1 tick (no immediate retries)")
        if any(delay > MAX_RETRY_DELAY_TICKS for delay in schedule):
            problems.append(f"retry delays must be <= {MAX_RETRY_DELAY_TICKS} ticks")
        if list(schedule) != sorted(schedule):
            problems.append("retry_schedule must be non-decreasing")
        return problems

    @property
    def world_tier(self):
        return WORLD_TIERS[self.world]

    @classmethod
    def from_json(cls, path: Path | str) -> "PlatformConfig":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ConfigError([f"unknown configuration keys: {unknown}"])
        if "retry_schedule" in data:
            data["retry_schedule"] = tuple(data["retry_schedule"])
        return cls(**data)
