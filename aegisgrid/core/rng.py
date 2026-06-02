"""Deterministic random number generation.

Every random decision in AegisGrid flows through a named stream derived from a
single root seed. Streams are independent: drawing from one stream never
affects another, so subsystems can evolve without perturbing each other's
randomness. This property is load-bearing for replay and debugging — given the
same seed, every subsystem sees exactly the same sequence of draws regardless
of what other subsystems do.
"""

from __future__ import annotations

import hashlib
import random


def derive_seed(root_seed: int, name: str) -> int:
    """Derive a stable 64-bit sub-seed for a named stream.

    Uses SHA-256 over the root seed and stream name so the mapping is stable
    across Python versions and platforms (unlike ``hash()``).
    """
    material = f"{root_seed}:{name}".encode("utf-8")
    digest = hashlib.sha256(material).digest()
    return int.from_bytes(digest[:8], "big")


class RngHub:
    """Factory for independent, deterministically-seeded random streams."""

    def __init__(self, root_seed: int) -> None:
        if not isinstance(root_seed, int):
            raise TypeError(f"root seed must be an int, got {type(root_seed).__name__}")
        self._root_seed = root_seed
        self._streams: dict[str, random.Random] = {}

    @property
    def root_seed(self) -> int:
        return self._root_seed

    def stream(self, name: str) -> random.Random:
        """Return the stream for ``name``, creating it on first use.

        Repeated calls with the same name return the same generator instance,
        so position within the sequence is preserved.
        """
        if not name:
            raise ValueError("stream name must be non-empty")
        existing = self._streams.get(name)
        if existing is not None:
            return existing
        rng = random.Random(derive_seed(self._root_seed, name))
        self._streams[name] = rng
        return rng

    def fork(self, name: str) -> "RngHub":
        """Create a child hub whose root seed is derived from this hub.

        Used to give scoped subsystems (e.g. one region's weather) their own
        namespace of streams without consuming draws from the parent.
        """
        return RngHub(derive_seed(self._root_seed, f"fork:{name}"))
