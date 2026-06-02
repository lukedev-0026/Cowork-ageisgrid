# Changelog

All notable changes to AegisGrid. Incident references point to
`docs/incidents/`.

## 1.0.0 — 2026-05-28

First production-ready release. Adds the Docker image (default command:
full test suite), CI gate scripts (`scripts/ci.sh`, `scripts/ci.ps1`) and
release validation tests covering national-scale generation and end-to-end
replay consistency.

## 2026-05 — Hardening

- Deterministic failure injection (tower outages, closures, congestion,
  breakdowns) with seed-stable plans.
- Terminal incidents tombstoned against resurrection by late redelivered
  events (INC-2026-05-A, found in the May recovery drill).
- Admin tooling (`python -m aegisgrid.admin`): inspect / verify / repair
  with deny-by-default role checks and a journaled audit trail for every
  attempt, allowed or denied.
- Platform configuration validated on construction; the zero-delay retry
  deploy (INC-2026-05-B) can no longer ship.
- End-to-end simulation runner with the journal-rebuild-equals-live-state
  invariant checked on every load test.

## 2026-04 — Performance

- Active-incident view maintained incrementally (was quadratic in incident
  count).
- Dispatch candidate ranking in one Dijkstra traversal instead of N.
- Benchmark harness with correctness gates (`python -m aegisgrid.bench`).
- Hospital capacity board with ICU-aware admission and nearest-accepting
  lookup.
- Projection dedup memory bounded via sequence high-water marks
  (INC-2026-04-A: 2 GiB applied-id set on the soak run).
- Journal compaction behind healthy checkpoints.

## 2026-03 — Migrations

- Event schema migration framework; chain validated gap-free, dry-run
  reports.
- Schema v2: incident escalation level, mandatory assignment station.
- Archive migration no longer deletes legacy assignments
  (INC-2026-03-A, 31k records); count preservation enforced.
- Replay routes events through the migration chain (INC-2026-03-B).
- In-place migration with checksummed backup, manifest and verified
  rollback; golden v1 corpus pins history semantics.

## 2026-02 — Observability

- Structured logging with bound correlation context; logs are
  byte-identical across same-seed runs.
- Metrics registry; histogram memory bounded after the 6 GiB soak
  (INC-2026-02-A).
- Communication network simulation: towers, partitions, message bus.
- Exponential backoff with dead-lettering replaced immediate retries
  (INC-2026-02-B retry storm).
- Health monitor and single-pane ops snapshot.

## 2026-01 — Concurrency and recovery

- Concurrent dispatch workers; per-resource leases after the 2026-01-10
  double-dispatch SEV-1 (postmortem in docs/incidents/).
- Idempotent event application (INC-2026-01-B dashboard double-counts).
- Checkpoints + replay recovery with the recovered-equals-never-crashed
  contract; order-independent multi-journal merge (INC-2026-01-C); atomic
  checksummed checkpoint writes with quarantine (INC-2026-01-D).
- State reconciliation for crash debris, legal transitions only.

## 2025-12 — Dispatch and events

- Shortest-time routing with live conditions; LRU route cache, later
  self-invalidating (INC-2025-12-B stale ETAs).
- Dispatch engine v1; priority queue after the starvation incident
  (INC-2025-12-A).
- Append-only event journal; journal-owned monotonic event identity
  (INC-2025-12-C same-tick collisions).
- Operational state projection with digest-based comparison.

## 2025-11 — Incidents and resources

- Incident lifecycle state machine and Poisson demand generator.
- Citizen cohorts with commuting activity model.
- Cross-process determinism fix (INC-2025-11-B, PYTHONHASHSEED).
- Resource state machine; phantom on-scene fast-track removed and fleet
  auditor added (INC-2025-11-C).
- Personnel, shifts, station readiness; night-shift wrap fix
  (INC-2025-11-D nation-wide zero readiness overnight).

## 2025-10 — Foundation

- Deterministic RNG streams, ids, simulation clock.
- World generation: provinces, cities, road network (connectivity
  guaranteed after INC-2025-10-A), facilities.
- Country assembly with the world-digest determinism harness; exact
  population allocation.
