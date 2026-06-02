"""Concurrent dispatch scheduling.

National-tier load pushed single-threaded dispatch past its budget, so the
scheduler fans the pending queue out to worker threads. The queue itself is
consumed under a lock (each incident is handled by exactly one worker);
workers then run the dispatch engine concurrently. Decisions are returned
sorted by incident id so callers see a deterministic shape.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass

from aegisgrid.dispatch.engine import DispatchDecision, DispatchEngine
from aegisgrid.incidents.model import Incident, IncidentStatus


@dataclass(frozen=True)
class WorkerError:
    incident_id: str
    error: str


class DispatchScheduler:
    def __init__(self, engine: DispatchEngine, worker_count: int = 4) -> None:
        if worker_count < 1:
            raise ValueError("scheduler needs at least one worker")
        self._engine = engine
        self._worker_count = worker_count

    def run(
        self, incidents: list[Incident], tick: int
    ) -> tuple[list[DispatchDecision], list[WorkerError]]:
        pending = deque(
            incident
            for incident in self._engine.queue_order(incidents)
            if incident.status is IncidentStatus.AWAITING_ASSIGNMENT
        )
        queue_lock = threading.Lock()
        decisions: list[DispatchDecision] = []
        errors: list[WorkerError] = []

        def worker() -> None:
            while True:
                with queue_lock:
                    if not pending:
                        return
                    incident = pending.popleft()
                try:
                    decision = self._engine.dispatch(incident, tick)
                except Exception as exc:  # noqa: BLE001 - workers must not die silently
                    with queue_lock:
                        errors.append(WorkerError(incident.incident_id, repr(exc)))
                    continue
                if decision is not None:
                    with queue_lock:
                        decisions.append(decision)

        threads = [
            threading.Thread(target=worker, name=f"dispatch-worker-{i}")
            for i in range(self._worker_count)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        decisions.sort(key=lambda d: d.incident_id)
        errors.sort(key=lambda e: e.incident_id)
        return decisions, errors
