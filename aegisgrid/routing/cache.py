"""Route caching.

Profiling a national-tier simulation showed ~70% of dispatch latency was
spent recomputing identical shortest routes. CachingRouter memoises routes
per (origin, destination) with LRU eviction.

Staleness is handled automatically: every lookup compares the road
conditions version against the version the cache was filled under, and the
cache self-invalidates on mismatch. Relying on callers to invalidate() after
condition changes quoted pre-storm ETAs for six hours during the December
storm exercise (INC-2025-12-B) — nobody owns "remembering to invalidate".
"""

from __future__ import annotations

from collections import OrderedDict

from aegisgrid.routing.router import Route, Router


class CachingRouter:
    def __init__(self, router: Router, max_entries: int = 10_000) -> None:
        if max_entries < 1:
            raise ValueError("cache needs room for at least one route")
        self._router = router
        self._max_entries = max_entries
        self._cache: OrderedDict[tuple[str, str], Route] = OrderedDict()
        self._filled_under_version = router.conditions_version
        self.hits = 0
        self.misses = 0
        self.auto_invalidations = 0

    def __len__(self) -> int:
        return len(self._cache)

    def _check_freshness(self) -> None:
        current = self._router.conditions_version
        if current != self._filled_under_version:
            if self._cache:
                self.auto_invalidations += 1
            self._cache.clear()
            self._filled_under_version = current

    def shortest_route(self, origin: str, destination: str) -> Route:
        self._check_freshness()
        key = (origin, destination)
        cached = self._cache.get(key)
        if cached is not None:
            self.hits += 1
            self._cache.move_to_end(key)
            return cached
        self.misses += 1
        route = self._router.shortest_route(origin, destination)
        self._cache[key] = route
        if len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)
        return route

    def travel_minutes(self, origin: str, destination: str) -> float:
        return self.shortest_route(origin, destination).minutes

    def times_from(self, origin: str, targets: set[str]) -> dict[str, float]:
        """Bulk queries are single-pass already; delegate after freshness check."""
        self._check_freshness()
        return self._router.times_from(origin, targets)

    def invalidate(self) -> None:
        """Drop every cached route. Call after material condition changes."""
        self._cache.clear()

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0
