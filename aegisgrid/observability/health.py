"""Health checks and the operational snapshot.

Several February incidents were diagnosed slowly because nobody could answer
"is the platform healthy right now?" in one place. The health monitor runs
registered checks (worst status wins) and the ops snapshot bundles health,
metrics and projected state into a single JSON-safe document — the thing a
dashboard renders and an on-call engineer reads first.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class HealthStatus(IntEnum):
    OK = 0
    DEGRADED = 1
    FAILING = 2


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: HealthStatus
    detail: str = ""


class HealthMonitor:
    def __init__(self) -> None:
        self._checks: dict[str, object] = {}

    def register(self, name: str, check) -> None:
        if not name:
            raise ValueError("health check needs a name")
        if name in self._checks:
            raise ValueError(f"duplicate health check: {name}")
        self._checks[name] = check

    def run_all(self) -> list[CheckResult]:
        results = []
        for name in sorted(self._checks):
            try:
                results.append(self._checks[name]())
            except Exception as exc:  # a crashing check is itself a failure
                results.append(CheckResult(name, HealthStatus.FAILING, f"check crashed: {exc!r}"))
        return results

    def overall(self) -> HealthStatus:
        results = self.run_all()
        if not results:
            return HealthStatus.OK
        return HealthStatus(max(r.status for r in results))


# -- standard checks ----------------------------------------------------------


def journal_integrity_check(journal):
    def check() -> CheckResult:
        problems = journal.verify_integrity()
        if problems:
            return CheckResult(
                "journal_integrity", HealthStatus.FAILING, "; ".join(problems[:3])
            )
        return CheckResult("journal_integrity", HealthStatus.OK, f"{len(journal)} events")

    return check


def fleet_consistency_check(fleet):
    from aegisgrid.resources.audit import find_state_inconsistencies

    def check() -> CheckResult:
        violations = find_state_inconsistencies(fleet)
        if violations:
            return CheckResult(
                "fleet_consistency",
                HealthStatus.FAILING,
                f"{len(violations)} state violations",
            )
        return CheckResult("fleet_consistency", HealthStatus.OK, f"{len(fleet)} units clean")

    return check


def dead_letter_check(sender, degraded_at: int = 1, failing_at: int = 20):
    def check() -> CheckResult:
        count = len(sender.dead_letters)
        if count >= failing_at:
            return CheckResult("dead_letters", HealthStatus.FAILING, f"{count} dead letters")
        if count >= degraded_at:
            return CheckResult("dead_letters", HealthStatus.DEGRADED, f"{count} dead letters")
        return CheckResult("dead_letters", HealthStatus.OK, "queue empty")

    return check


def ops_snapshot(projection, metrics, monitor: HealthMonitor) -> dict:
    """Single JSON-safe document for dashboards and on-call triage."""
    results = monitor.run_all()
    return {
        "health": {
            "overall": HealthStatus(max((r.status for r in results), default=HealthStatus.OK)).name,
            "checks": [
                {"name": r.name, "status": r.status.name, "detail": r.detail} for r in results
            ],
        },
        "operations": {
            "active_incidents": len(projection.active_incidents()),
            "engaged_resources": len(projection.engaged_resources()),
            "closed_roads": sorted(projection.closed_roads),
            "counters": dict(projection.counters),
            "duplicates_skipped": projection.duplicates_skipped,
        },
        "metrics": metrics.snapshot(),
    }
