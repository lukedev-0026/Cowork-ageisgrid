# Postmortem: archive migration deleted dispatch history (SEV-2)

**Date:** 2026-03-09
**Status:** resolved
**Owners:** platform / data

## Impact

The Q1 archive migration to schema v2 silently dropped 31,407
`resource_assigned` events — every assignment recorded before station ids
existed. Quarterly jurisdiction reports under-counted dispatches by ~18%.
The original archives were intact (the migrator never modifies its source),
so no data was permanently lost; the migrated copies were regenerated after
the fix.

## Root cause

Two decisions composed badly:

1. The v1→v2 upcaster raised `MigrationError` for assignments without a
   `station_id`, on the theory that a mandatory field must not be guessed.
2. `migrate_journal_file` defaulted to `on_error="skip"`, on the theory
   that one bad record should not block an archive rewrite.

Each was defensible alone. Together they meant "every legacy assignment is
silently deleted". Nothing compared input and output counts.

## Fix

- The upcaster backfills `station_id = "STN-UNKNOWN"`. An assignment with
  an unknown station is still an assignment; reports group the sentinel
  separately rather than guessing.
- `migrate_journal_file` defaults to strict and refuses to write a
  destination that contains fewer events than it read.
- Regression suite pins the count-preservation invariant.

## Lessons

- Loss-tolerant defaults and strict validators must not be composed
  silently; the loss-tolerant path is now an explicit opt-in.
- Every bulk rewrite needs an input/output count check, however obvious
  it feels.
