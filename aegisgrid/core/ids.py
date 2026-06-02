"""Deterministic identifier generation.

Entity identifiers must be stable across runs with the same seed (for replay
and snapshot comparison) and unique within a run. Content-derived ids are used
for generated world entities; sequential allocators are used for runtime
entities such as incidents and events.
"""

from __future__ import annotations

import hashlib


def entity_id(prefix: str, *parts: object) -> str:
    """Stable content-derived identifier, e.g. ``HOSP-3f9a2c1d``.

    The same prefix and parts always produce the same id, so generated worlds
    are byte-for-byte comparable across runs.
    """
    if not prefix:
        raise ValueError("id prefix must be non-empty")
    material = "\x1f".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(material).hexdigest()[:8]
    return f"{prefix}-{digest}"


class SequentialAllocator:
    """Allocates ``PREFIX-000001``-style ids in deterministic order."""

    def __init__(self, prefix: str, width: int = 6) -> None:
        if not prefix:
            raise ValueError("id prefix must be non-empty")
        self._prefix = prefix
        self._width = width
        self._next = 1

    def allocate(self) -> str:
        value = f"{self._prefix}-{self._next:0{self._width}d}"
        self._next += 1
        return value

    @property
    def allocated_count(self) -> int:
        return self._next - 1
