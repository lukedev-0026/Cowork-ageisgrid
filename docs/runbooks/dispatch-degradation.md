# Runbook: dispatch degradation

**Audience:** on-call operator.

## Symptoms and first checks

| Symptom | First check |
| --- | --- |
| ETAs look stale after weather/closures | Route cache self-invalidates on the conditions version (INC-2025-12-B); confirm `auto_invalidations` is moving |
| Critical incidents waiting behind minor ones | Queue is ordered severity → deadline → id (INC-2025-12-A); shuffled arrival order must not matter |
| Zero readiness overnight | Night-shift wrap bug was INC-2025-11-D; check `station_readiness` at 03:00 sim time |
| Worker errors in scheduling rounds | Any non-zero `WorkerError` count is abnormal since leases landed (SEV-1 2026-01-10); treat as a regression |
| Send volume spiking during an outage | Backoff sender must space retries 1/2/4/8/16 ticks and dead-letter after the schedule (INC-2026-02-B); a flat retry line means config regression — check `retry_schedule` validation |

## Useful commands

```
python -m aegisgrid.admin --as-role viewer inspect <journal>
python -m aegisgrid.bench dispatch_round
```

The benchmark's correctness gate (no worker errors, no double claims) is
the same invariant the SEV-1 regression suite pins; if it fails in CI, do
not ship.
