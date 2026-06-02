# Runbook: journal schema migration

**Audience:** ADMIN only.

## Procedure

1. **Dry-run first.** `MigrationRunner.dry_run` reports event counts by
   version and every event that would fail. A non-empty error list blocks
   the migration — do not work around it with `on_error="skip"` (that mode
   deleted 31k dispatch records in March, see
   `docs/incidents/2026-03-09-vanished-dispatch-history.md`).

2. **Migrate in place** with `aegisgrid.migration.manifest.migrate_in_place`.
   It dry-runs, writes a checksummed backup (`<journal>.bak`), swaps the
   migrated file in atomically and records `<journal>.migration.json`.

3. **Validate**: event counts in the manifest must satisfy
   `written == read, skipped == 0`, and a `verify` against the migrated
   journal must pass.

4. **Rollback** (if validation fails):
   `aegisgrid.migration.manifest.rollback` restores the backup only after
   its checksum matches the manifest. A failed checksum means the backup
   itself is damaged — stop and escalate; do not improvise.

## Invariants that must never break

- Migration preserves event count. The migrator refuses to write fewer
  events than it read.
- Migration never mutates identity metadata (ids, ticks, sequences,
  correlation ids).
- Replay routes all events through the migration chain, so historical
  journals stay replayable without pre-processing.
