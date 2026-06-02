# Runbook: crash recovery

**Audience:** on-call operator (OPERATOR role; repairs need ADMIN)

## When to use

A projection node crashed or was killed, and you need it back with state
identical to a node that never crashed.

## Procedure

1. **Verify the journal and checkpoints before touching anything:**

   ```
   python -m aegisgrid.admin --as-role operator verify <journal> <checkpoint-dir>
   ```

   Exit code 0 means journal integrity holds and a recovery would match a
   cold rebuild. Non-zero: read `journal_problems` in the output; escalate
   to ADMIN before proceeding.

2. **Recover.** Recovery loads the newest *healthy* checkpoint (corrupt
   ones are quarantined automatically as `*.corrupt`) and replays the
   journal tail. Boundary overlaps are harmless — application is
   idempotent.

3. **If checkpoints were quarantined**, run a repair to compact behind the
   newest healthy one and regenerate state:

   ```
   python -m aegisgrid.admin --as-role admin repair <journal> <checkpoint-dir>
   ```

4. **Confirm** with another `verify`. The recovered digest must equal the
   cold-rebuild digest; anything else is a SEV-1 (see the recovery
   guarantees in `aegisgrid/recovery/replay.py`).

## Known traps

- Never hand-edit a checkpoint: the checksum will fail and the file will be
  quarantined on next load (that is the system working, not a bug).
- Resolved incidents reappearing after recovery was INC-2026-05-A; the
  projection tombstones terminal incidents now. If you see resurrections,
  check `counters.resurrections_blocked` first — non-zero means the guard
  is doing its job.
- Orphaned assignments after a crashed worker: run state reconciliation
  (`aegisgrid.recovery.reconcile`); it only uses legal state transitions
  and is idempotent.
