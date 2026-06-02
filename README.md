# AegisGrid

National emergency response coordination platform for the fictional country
of Norland. AegisGrid generates a complete national operating environment —
regions, cities, road networks, hospitals, emergency stations, citizens,
communication infrastructure — and coordinates emergency response on top of
it: incident demand, concurrent dispatch, hospital capacity, journaling,
recovery, replay and migration.

Everything is generated programmatically from deterministic seeds. There are
no external APIs, datasets or services. Two runs with the same seed produce
identical worlds, identical incident streams and identical state digests —
that property underpins replay verification, recovery checks and most of the
regression suite.

## Architecture

Event sourcing end to end: every meaningful action is an immutable event in
an append-only journal, and operational state is always a projection of
event history.

| Package | Responsibility |
| --- | --- |
| `aegisgrid/core` | Deterministic RNG streams, ids, simulation clock, validated configuration |
| `aegisgrid/worldgen` | Country generation: regions, cities, roads, facilities, citizen cohorts |
| `aegisgrid/incidents` | Incident lifecycle state machine and Poisson demand generation |
| `aegisgrid/resources` | Fleet and personnel state machines, consistency auditing |
| `aegisgrid/routing` | Shortest-time routing over live conditions, self-invalidating cache |
| `aegisgrid/dispatch` | Dispatch engine, priority queue, concurrent scheduler, per-resource leases |
| `aegisgrid/hospitals` | Capacity board: ER/ICU occupancy, nearest-accepting lookup |
| `aegisgrid/comms` | Tower network, partitions, message bus with backoff and dead-lettering |
| `aegisgrid/events` | Event model and append-only journal (journal-owned identity) |
| `aegisgrid/projections` | Operational state projection: idempotent, tombstoned, incrementally indexed |
| `aegisgrid/recovery` | Checkpoints, replay, reconciliation, compaction |
| `aegisgrid/migration` | Schema migration chain, upcasters, manifest/rollback tooling |
| `aegisgrid/observability` | Structured logging, metrics, health checks, ops snapshot |
| `aegisgrid/faults` | Deterministic failure injection |
| `aegisgrid/bench` | Benchmark harness with correctness gates |
| `aegisgrid/admin` | Operator CLI with role-based access and audit trail |
| `aegisgrid/runner.py` | End-to-end simulation loop tying every subsystem together |

## Usage

```bash
# full test suite (the system of record for correctness)
python -m pytest

# benchmarks with correctness gates
python -m aegisgrid.bench

# operator tooling
python -m aegisgrid.admin --as-role viewer inspect var/journal.jsonl
python -m aegisgrid.admin --as-role operator verify var/journal.jsonl var/checkpoints
```

Runbooks live in `docs/runbooks/`; incident postmortems in
`docs/incidents/`. The changelog (`CHANGELOG.md`) tracks eight months of
operational history, including the incidents that shaped the architecture.

## Development

Python 3.11+, no runtime dependencies outside the standard library;
`pytest` is the only development dependency.

### Docker

The image's default command is the full test suite, so building and running
the container reproduces release validation anywhere:

```bash
docker build -t aegisgrid .
docker run --rm aegisgrid                       # full test suite
docker run --rm aegisgrid python -m aegisgrid.bench
docker run --rm aegisgrid sh scripts/ci.sh      # tests + benchmark gates
```

### Invariants the test suite enforces

- Same seed ⇒ identical world digest, incident stream and state digest,
  across processes and hash seeds.
- A recovered projection is indistinguishable from one that never crashed.
- Rebuilding the journal reproduces the live projection exactly, at any
  dispatch concurrency.
- No resource is ever claimed by two incidents; the fleet always passes
  the state audit.
- Migration preserves event count and never mutates identity metadata.
