import json

import pytest

from aegisgrid.bench.harness import BenchmarkSuite, results_to_dict


@pytest.fixture(scope="module")
def results():
    return BenchmarkSuite(seed=2025).run()


def test_all_cases_pass_their_correctness_gates(results):
    failing = [r.name for r in results if not r.ok]
    assert failing == []


def test_every_registered_case_runs(results):
    assert [r.name for r in results] == BenchmarkSuite().case_names()


def test_metrics_include_timing_and_workload(results):
    by_name = {r.name: r for r in results}
    assert by_name["world_generation"].metrics["cities"] > 0
    assert by_name["incident_stream"].metrics["incidents_per_day"] > 0
    assert by_name["dispatch_round"].metrics["incidents"] > 0
    assert by_name["recovery_roundtrip"].metrics["events"] == 2000
    assert all(r.metrics["elapsed_s"] >= 0 for r in results)


def test_correctness_digests_are_deterministic():
    a = {r.name: r.metrics.get("digest") for r in BenchmarkSuite(seed=7).run(["world_generation"])}
    b = {r.name: r.metrics.get("digest") for r in BenchmarkSuite(seed=7).run(["world_generation"])}
    assert a == b


def test_unknown_case_raises():
    with pytest.raises(ValueError, match="unknown benchmark case"):
        BenchmarkSuite().run(["quantum_dispatch"])


def test_selective_run():
    results = BenchmarkSuite().run(["incident_stream"])
    assert [r.name for r in results] == ["incident_stream"]


def test_results_serialize_to_json(results):
    payload = results_to_dict(results)
    encoded = json.dumps(payload)
    assert "world_generation" in encoded


def test_dispatch_round_reports_cache_effectiveness(results):
    by_name = {r.name: r for r in results}
    assert 0.0 <= by_name["dispatch_round"].metrics["cache_hit_rate"] <= 1.0
