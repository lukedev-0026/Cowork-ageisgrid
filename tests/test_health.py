import json

import pytest

from aegisgrid.comms.network import BackoffSender, CommsNetwork, MessageBus
from aegisgrid.events.journal import EventJournal
from aegisgrid.observability.health import (
    CheckResult,
    HealthMonitor,
    HealthStatus,
    dead_letter_check,
    fleet_consistency_check,
    journal_integrity_check,
    ops_snapshot,
)
from aegisgrid.observability.metrics import MetricsRegistry
from aegisgrid.projections.state import OperationalProjection
from aegisgrid.resources.model import Resource, ResourceState
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV


def ok_check(name="always_ok"):
    return lambda: CheckResult(name, HealthStatus.OK)


def test_overall_is_worst_of_all_checks():
    monitor = HealthMonitor()
    monitor.register("a", ok_check("a"))
    monitor.register("b", lambda: CheckResult("b", HealthStatus.DEGRADED, "meh"))
    assert monitor.overall() is HealthStatus.DEGRADED
    monitor.register("c", lambda: CheckResult("c", HealthStatus.FAILING, "down"))
    assert monitor.overall() is HealthStatus.FAILING


def test_empty_monitor_is_ok():
    assert HealthMonitor().overall() is HealthStatus.OK


def test_crashing_check_reports_failing_not_raises():
    monitor = HealthMonitor()

    def boom():
        raise RuntimeError("dead")

    monitor.register("boom", boom)
    results = monitor.run_all()
    assert results[0].status is HealthStatus.FAILING
    assert "check crashed" in results[0].detail


def test_duplicate_registration_rejected():
    monitor = HealthMonitor()
    monitor.register("a", ok_check())
    with pytest.raises(ValueError):
        monitor.register("a", ok_check())


def test_journal_integrity_check_flags_problems(tmp_path):
    from aegisgrid.events.model import Event

    path = tmp_path / "journal.jsonl"
    a = Event(event_id="EVT-a", tick=10, origin="sim", event_type="x")
    b = Event(event_id="EVT-a", tick=11, origin="sim", event_type="x")
    path.write_text(a.to_record() + "\n" + b.to_record() + "\n", encoding="utf-8")
    check = journal_integrity_check(EventJournal(path))
    assert check().status is HealthStatus.FAILING


def test_fleet_consistency_check():
    clean = Resource(
        resource_id="RES-1", kind="ambulance", home_station_id="S", home_city_id="C",
        region_id="R",
    )
    assert fleet_consistency_check([clean])().status is HealthStatus.OK
    broken = Resource(
        resource_id="RES-2", kind="ambulance", home_station_id="S", home_city_id="C",
        region_id="R", state=ResourceState.ON_SCENE,
    )
    assert fleet_consistency_check([clean, broken])().status is HealthStatus.FAILING


def test_dead_letter_thresholds():
    country = Country.generate(2025, DEV)
    sender = BackoffSender(MessageBus(CommsNetwork(country.facilities)))
    check = dead_letter_check(sender, degraded_at=1, failing_at=3)
    assert check().status is HealthStatus.OK
    sender.dead_letters.extend(["m1"])
    assert check().status is HealthStatus.DEGRADED
    sender.dead_letters.extend(["m2", "m3"])
    assert check().status is HealthStatus.FAILING


def test_ops_snapshot_is_json_safe_and_complete():
    monitor = HealthMonitor()
    monitor.register("always_ok", ok_check())
    metrics = MetricsRegistry()
    metrics.counter("dispatches").inc(7)
    snapshot = ops_snapshot(OperationalProjection(), metrics, monitor)
    json.dumps(snapshot)
    assert snapshot["health"]["overall"] == "OK"
    assert snapshot["operations"]["active_incidents"] == 0
    assert snapshot["metrics"]["counters"]["dispatches"] == 7


def test_checks_run_in_deterministic_order():
    monitor = HealthMonitor()
    monitor.register("zeta", ok_check("zeta"))
    monitor.register("alpha", ok_check("alpha"))
    assert [r.name for r in monitor.run_all()] == ["alpha", "zeta"]
