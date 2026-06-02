"""Communication network simulation.

Dispatch traffic between regions and the national centre rides on the
generated tower infrastructure. A region is connected while at least one of
its towers is healthy; tower failures (and regional partitions) are normal
operating conditions the platform must ride through, not exceptional ones.

Message sending is fallible: a send into a disconnected region fails and the
caller decides how to retry. The platform must keep operating for connected
regions while a partition lasts.
"""

from __future__ import annotations

from dataclasses import dataclass

from aegisgrid.worldgen.facilities import Facilities


@dataclass(frozen=True)
class Message:
    message_id: str
    region_id: str
    kind: str
    payload: dict


class CommsNetwork:
    def __init__(self, facilities: Facilities) -> None:
        self._towers_by_region: dict[str, set[str]] = {}
        self._failed: set[str] = set()
        self._known: set[str] = set()
        for tower in facilities.towers:
            self._towers_by_region.setdefault(tower.region_id, set()).add(tower.tower_id)
            self._known.add(tower.tower_id)

    def fail_tower(self, tower_id: str) -> None:
        if tower_id not in self._known:
            raise KeyError(f"unknown tower: {tower_id}")
        self._failed.add(tower_id)

    def restore_tower(self, tower_id: str) -> None:
        if tower_id not in self._known:
            raise KeyError(f"unknown tower: {tower_id}")
        self._failed.discard(tower_id)

    def healthy_towers(self, region_id: str) -> set[str]:
        return self._towers_by_region.get(region_id, set()) - self._failed

    def is_region_connected(self, region_id: str) -> bool:
        return bool(self.healthy_towers(region_id))

    def disconnected_regions(self) -> list[str]:
        return sorted(
            region
            for region, towers in self._towers_by_region.items()
            if not (towers - self._failed)
        )


class SendFailed(Exception):
    pass


class MessageBus:
    """Delivers messages into regions over the comms network."""

    def __init__(self, network: CommsNetwork) -> None:
        self._network = network
        self.delivered: list[Message] = []
        self.send_attempts = 0

    def send(self, message: Message) -> None:
        self.send_attempts += 1
        if not self._network.is_region_connected(message.region_id):
            raise SendFailed(f"region {message.region_id} is disconnected")
        self.delivered.append(message)


@dataclass
class _PendingSend:
    message: Message
    attempts: int
    next_attempt_tick: int


class BackoffSender:
    """Retries failed sends on an exponential backoff schedule.

    The original sender retried failed sends immediately, up to 100 times in
    a single call. During the February tower outage every queued dispatch
    order hammered the bus 100x per tick — send volume went 40x over normal
    and the dispatch loop blew its tick budget (INC-2026-02-B). Retries are
    now spaced by SCHEDULE ticks; a message that exhausts the schedule lands
    in the dead-letter queue for operator review instead of retrying forever.
    """

    SCHEDULE = (1, 2, 4, 8, 16)

    def __init__(self, bus: MessageBus) -> None:
        self._bus = bus
        self._pending: list[_PendingSend] = []
        self.dead_letters: list[Message] = []
        self.retries_performed = 0

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def send(self, message: Message, tick: int) -> bool:
        """One delivery attempt now; on failure, schedule the first retry."""
        try:
            self._bus.send(message)
            return True
        except SendFailed:
            self._pending.append(
                _PendingSend(message, attempts=1, next_attempt_tick=tick + self.SCHEDULE[0])
            )
            return False

    def process_tick(self, tick: int) -> dict[str, int]:
        """Retry everything due at ``tick``. Returns delivery accounting."""
        delivered = 0
        dead = 0
        still_pending: list[_PendingSend] = []
        due = sorted(
            (p for p in self._pending if p.next_attempt_tick <= tick),
            key=lambda p: (p.next_attempt_tick, p.message.message_id),
        )
        not_due = [p for p in self._pending if p.next_attempt_tick > tick]
        for entry in due:
            self.retries_performed += 1
            try:
                self._bus.send(entry.message)
                delivered += 1
            except SendFailed:
                if entry.attempts >= len(self.SCHEDULE):
                    self.dead_letters.append(entry.message)
                    dead += 1
                else:
                    delay = self.SCHEDULE[entry.attempts]
                    still_pending.append(
                        _PendingSend(entry.message, entry.attempts + 1, tick + delay)
                    )
        self._pending = not_due + still_pending
        return {"delivered": delivered, "dead_lettered": dead, "still_pending": len(self._pending)}
