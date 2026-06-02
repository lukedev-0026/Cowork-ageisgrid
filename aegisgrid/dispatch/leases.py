"""Per-resource leases.

Concurrent dispatch workers race on check-then-act: two workers both observe
a unit as available and both try to reserve it. The second reservation used
to throw inside the worker, the incident went back unserved, and during the
2026-01-10 storm surge two crews were logged against one incident while a
neighbouring cardiac arrest got nobody (SEV-1, see
docs/incidents/2026-01-10-dispatch-race.md).

A lease serializes the right to mutate one resource's state. Acquisition is
atomic under the registry lock; only the holder may release. Leases are
short-lived — held only across the reserve/dispatch critical section.
"""

from __future__ import annotations

import threading


class LeaseError(Exception):
    pass


class LeaseRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holders: dict[str, str] = {}

    def try_acquire(self, resource_id: str, owner: str) -> bool:
        """Atomically claim a resource for ``owner``. False if already held."""
        if not owner:
            raise LeaseError("lease owner must be non-empty")
        with self._lock:
            current = self._holders.get(resource_id)
            if current is not None and current != owner:
                return False
            self._holders[resource_id] = owner
            return True

    def release(self, resource_id: str, owner: str) -> None:
        with self._lock:
            current = self._holders.get(resource_id)
            if current is None:
                raise LeaseError(f"no lease held on {resource_id}")
            if current != owner:
                raise LeaseError(
                    f"{owner} cannot release {resource_id}; lease held by {current}"
                )
            del self._holders[resource_id]

    def holder(self, resource_id: str) -> str | None:
        with self._lock:
            return self._holders.get(resource_id)

    def active_leases(self) -> dict[str, str]:
        with self._lock:
            return dict(self._holders)
