"""Benchmark harness.

Each case exercises one subsystem end-to-end under a deterministic seed and
reports throughput metrics *and* a correctness gate. Timing numbers are
informational (they vary by machine); the ``ok`` flag is not — a benchmark
that produces wrong state fails regardless of how fast it ran. Performance
work goes through this harness so speedups can never silently trade away
correctness.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from aegisgrid.core.clock import SimClock
from aegisgrid.core.rng import RngHub
from aegisgrid.dispatch.engine import DispatchEngine
from aegisgrid.dispatch.scheduler import DispatchScheduler
from aegisgrid.events.journal import EventJournal
from aegisgrid.incidents.generator import IncidentGenerator, incident_stream_digest
from aegisgrid.recovery.checkpoint import CheckpointStore
from aegisgrid.recovery.replay import ReplayEngine
from aegisgrid.resources.model import generate_fleet
from aegisgrid.routing.cache import CachingRouter
from aegisgrid.routing.conditions import RoadConditions
from aegisgrid.routing.router import Router
from aegisgrid.worldgen.country import Country
from aegisgrid.worldgen.spec import DEV, WorldSpec


@dataclass
class BenchmarkResult:
    name: str
    ok: bool
    detail: str
    metrics: dict = field(default_factory=dict)


class BenchmarkSuite:
    def __init__(self, seed: int = 2025, spec: WorldSpec = DEV, tmp_dir=None) -> None:
        self._seed = seed
        self._spec = spec
        self._tmp_dir = tmp_dir

    def case_names(self) -> list[str]:
        return ["world_generation", "incident_stream", "dispatch_round", "recovery_roundtrip"]

    def run(self, names: list[str] | None = None) -> list[BenchmarkResult]:
        names = names if names is not None else self.case_names()
        results = []
        for name in names:
            case = getattr(self, f"_case_{name}", None)
            if case is None:
                raise ValueError(f"unknown benchmark case: {name}")
            results.append(case())
        return results

    # -- cases ---------------------------------------------------------------

    def _case_world_generation(self) -> BenchmarkResult:
        start = time.perf_counter()
        country = Country.generate(self._seed, self._spec)
        elapsed = time.perf_counter() - start
        digest = country.world_digest()
        ok = digest == Country.generate(self._seed, self._spec).world_digest()
        return BenchmarkResult(
            "world_generation",
            ok,
            "digest stable across regeneration" if ok else "DIGEST DIVERGED",
            {
                "elapsed_s": elapsed,
                "cities": len(country.cities()),
                "roads": len(country.roads.segments),
                "digest": digest[:16],
            },
        )

    def _case_incident_stream(self) -> BenchmarkResult:
        country = Country.generate(self._seed, self._spec)
        generator = IncidentGenerator(country, RngHub(self._seed))
        start = time.perf_counter()
        incidents = generator.generate_window(SimClock(), 24 * 60)
        elapsed = time.perf_counter() - start
        digest = incident_stream_digest(incidents)
        rerun = IncidentGenerator(country, RngHub(self._seed)).generate_window(SimClock(), 24 * 60)
        ok = digest == incident_stream_digest(rerun)
        return BenchmarkResult(
            "incident_stream",
            ok,
            "stream digest stable" if ok else "STREAM DIVERGED",
            {"elapsed_s": elapsed, "incidents_per_day": len(incidents), "digest": digest[:16]},
        )

    def _case_dispatch_round(self) -> BenchmarkResult:
        country = Country.generate(self._seed, self._spec)
        hub = RngHub(self._seed)
        fleet = generate_fleet(hub, country, country.facilities)
        router = CachingRouter(Router(country.roads, RoadConditions(country.roads)))
        engine = DispatchEngine(fleet, router)
        incidents = IncidentGenerator(country, hub).generate_window(SimClock(), 6 * 60)
        start = time.perf_counter()
        decisions, errors = DispatchScheduler(engine, worker_count=4).run(incidents, tick=360)
        elapsed = time.perf_counter() - start
        claimed = [rid for d in decisions for rid in d.resource_ids]
        ok = not errors and len(claimed) == len(set(claimed))
        return BenchmarkResult(
            "dispatch_round",
            ok,
            "no worker errors, no double claims" if ok else f"{len(errors)} errors",
            {
                "elapsed_s": elapsed,
                "incidents": len(incidents),
                "dispatched": len(decisions),
                "cache_hit_rate": round(router.hit_rate, 4),
            },
        )

    def _case_recovery_roundtrip(self) -> BenchmarkResult:
        import tempfile

        journal = EventJournal()
        for i in range(2000):
            journal.append(
                tick=i,
                origin="incidents",
                event_type="incident_created",
                payload={"incident_id": f"INC-{i:06d}", "severity": 2, "city_id": "C"},
            )
        with tempfile.TemporaryDirectory(dir=self._tmp_dir) as tmp:
            store = CheckpointStore(tmp)
            engine = ReplayEngine(journal, store)
            projection = engine.rebuild_full()
            store.save(projection, 1000)
            start = time.perf_counter()
            ok = engine.verify_recovery()
            elapsed = time.perf_counter() - start
        return BenchmarkResult(
            "recovery_roundtrip",
            ok,
            "recovered state matches cold rebuild" if ok else "RECOVERY DIVERGED",
            {"elapsed_s": elapsed, "events": len(journal)},
        )


def results_to_dict(results: list[BenchmarkResult]) -> dict:
    return {
        r.name: {"ok": r.ok, "detail": r.detail, "metrics": r.metrics} for r in results
    }
