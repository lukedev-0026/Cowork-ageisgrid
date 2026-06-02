# Postmortem: concurrent dispatch race (SEV-1)

**Date:** 2026-01-10 (simulated storm surge exercise)
**Status:** resolved
**Owners:** dispatch

## Impact

During the national storm-surge load exercise, the eight-worker dispatch
pool produced:

- 14 worker thread errors (`InvalidResourceTransition`) over 90 simulated
  minutes; each error returned the incident to the queue unserved.
- One confirmed double response: two ambulance crews logged against
  INC-031882 while the adjacent cardiac arrest INC-031885 had no unit for
  11 minutes (SLA 12).

## Root cause

`DispatchEngine.dispatch` ranked candidates and then mutated resource state
without coordination. Two workers could both observe the same unit as
available (check) before either reserved it (act). The loser of the race
threw `InvalidResourceTransition`, and in one interleaving — release racing
a fresh reservation — both reservations succeeded against different state
snapshots.

Worker errors were captured (scheduler design) but treated as noise: there
was no alert on the `WorkerError` count, so the pattern went unnoticed until
the double response was spotted manually.

## Fix

- Per-resource leases (`dispatch/leases.py`): claiming a unit is atomic
  under the registry lock; dispatch re-checks availability *after* the lease
  is held; only the holder may release.
- Lease registry is always on — the engine creates one even for
  single-threaded use, so safety does not depend on caller configuration.
- Stress regression test: 8 workers contending for a deliberately scarce
  fleet must produce zero worker errors and zero duplicate unit claims.

## Follow-ups

- [ ] Alert when `WorkerError` count is non-zero in a scheduling round
      (needs the metrics initiative, planned next month).
- [ ] Reconciliation pass for assignments orphaned by crashed workers.
