"""End-to-end load tests.

Two invariants matter at any concurrency: the journal must rebuild to
exactly the live projection, and the fleet must end consistent. Full
run-to-run determinism additionally requires a single dispatch worker
(concurrent workers race for units; every outcome is valid, but which valid
outcome you get depends on thread timing - documented behaviour).
"""

from aegisgrid.core.config import PlatformConfig
from aegisgrid.resources.audit import find_state_inconsistencies
from aegisgrid.runner import SimulationRunner

SINGLE = PlatformConfig(seed=2025, world="dev", dispatch_workers=1)
CONCURRENT = PlatformConfig(seed=2025, world="dev", dispatch_workers=4)


def test_run_is_deterministic_with_single_worker():
    a = SimulationRunner(SINGLE).run(360)
    b = SimulationRunner(SINGLE).run(360)
    assert a == b
    assert a.incidents_created > 0


def test_replay_matches_live_state_at_any_concurrency():
    report = SimulationRunner(CONCURRENT).run(360)
    assert report.replay_consistent
    assert report.worker_errors == 0


def test_fault_injected_run_is_deterministic_and_consistent():
    a = SimulationRunner(SINGLE, with_faults=True).run(360)
    b = SimulationRunner(SINGLE, with_faults=True).run(360)
    assert a == b
    assert a.faults_applied > 0
    assert a.replay_consistent


def test_incidents_resolve_and_sla_accounting_balances():
    report = SimulationRunner(SINGLE).run(720)
    assert report.incidents_resolved > 0
    assert report.sla_met + report.sla_missed == report.incidents_dispatched
    assert report.incidents_dispatched <= report.incidents_created


def test_fleet_is_consistent_after_a_run():
    runner = SimulationRunner(CONCURRENT)
    runner.run(360)
    assert find_state_inconsistencies(runner.fleet) == []


def test_journal_integrity_holds_after_a_run():
    runner = SimulationRunner(SINGLE)
    runner.run(360)
    assert runner.journal.verify_integrity() == []


def test_hospital_admissions_match_board_occupancy():
    runner = SimulationRunner(SINGLE)
    report = runner.run(1440)
    total_occupied = sum(
        ward.emergency_occupied for ward in runner.hospitals._wards.values()
    )
    assert report.hospital_admissions == total_occupied


def test_unserved_incidents_are_reported_not_lost():
    runner = SimulationRunner(SINGLE)
    report = runner.run(360)
    still_waiting = sum(
        1 for i in runner._open.values() if i.status.value == "awaiting_assignment"
    )
    assert report.incidents_unserved == still_waiting
