"""Region and city generation.

Regions are Norland's administrative provinces. Each region has a climate
profile, a population and a set of cities placed around its geographic centre.
Population is distributed first across regions (urban regions are heavier),
then across each region's cities proportionally to a deterministic size draw.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aegisgrid.core.ids import entity_id
from aegisgrid.core.rng import RngHub

CLIMATES = ("coastal", "plains", "highland", "urban")

_NAME_PREFIXES = (
    "Nor", "Vest", "Ost", "Sol", "Hav", "Berg", "Lund", "Eld", "Frost", "Gran",
    "Holm", "Kald", "Lys", "Myr", "Skog", "Strand", "Tind", "Vik", "Ash", "Dal",
)
_NAME_SUFFIXES = (
    "vik", "stad", "berg", "dal", "fjord", "haven", "mark", "nes", "sund", "by",
)


def _make_name(rng, used: set[str]) -> str:
    """Draw a unique synthetic place name."""
    while True:
        name = rng.choice(_NAME_PREFIXES) + rng.choice(_NAME_SUFFIXES)
        if name not in used:
            used.add(name)
            return name


@dataclass(frozen=True)
class City:
    city_id: str
    name: str
    region_id: str
    x_km: float
    y_km: float
    population: int


@dataclass
class Region:
    region_id: str
    name: str
    index: int
    climate: str
    population: int
    center_x_km: float
    center_y_km: float
    cities: list[City] = field(default_factory=list)


def generate_regions(hub: RngHub, spec) -> list[Region]:
    """Generate regions with cities. Deterministic for a given hub seed."""
    rng = hub.stream("worldgen.regions")
    used_names: set[str] = set()

    # Region population weights: a few dominant urban provinces, a long rural tail.
    weights = sorted((rng.lognormvariate(0.0, 0.9) for _ in range(spec.region_count)), reverse=True)
    total_weight = sum(weights)

    regions: list[Region] = []
    for index in range(spec.region_count):
        name = _make_name(rng, used_names)
        climate = "urban" if index < max(1, spec.region_count // 5) else rng.choice(CLIMATES[:3])
        population = int(spec.population * weights[index] / total_weight)
        center_x = round(rng.uniform(0.05, 0.95) * spec.map_width_km, 3)
        center_y = round(rng.uniform(0.05, 0.95) * spec.map_height_km, 3)
        regions.append(
            Region(
                region_id=entity_id("REG", hub.root_seed, "region", index),
                name=name,
                index=index,
                climate=climate,
                population=population,
                center_x_km=center_x,
                center_y_km=center_y,
            )
        )

    _place_cities(rng, spec, regions, used_names)
    return regions


def allocate_exactly(total: int, weights: list[float]) -> list[int]:
    """Largest-remainder allocation: integer shares that sum exactly to total.

    Naive per-share rounding drifted city populations away from regional
    totals (up to a few thousand citizens per region), which skewed facility
    density and incident rates derived from them.
    """
    if total < 0:
        raise ValueError("total must be >= 0")
    if not weights:
        raise ValueError("at least one weight required")
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    weight_sum = sum(weights)
    if weight_sum == 0:
        weights = [1.0] * len(weights)
        weight_sum = float(len(weights))
    raw = [total * w / weight_sum for w in weights]
    shares = [int(x) for x in raw]
    shortfall = total - sum(shares)
    by_remainder = sorted(range(len(raw)), key=lambda i: (raw[i] - shares[i], -i), reverse=True)
    for i in by_remainder[:shortfall]:
        shares[i] += 1
    return shares


def _place_cities(rng, spec, regions: list[Region], used_names: set[str]) -> None:
    # Every region gets one city; the remainder go to regions by population weight.
    counts = {region.region_id: 1 for region in regions}
    remaining = spec.city_count - len(regions)
    total_pop = sum(r.population for r in regions) or 1
    for _ in range(remaining):
        pick = rng.choices(regions, weights=[r.population + 1 for r in regions], k=1)[0]
        counts[pick.region_id] += 1
    del total_pop

    for region in regions:
        n = counts[region.region_id]
        sizes = [rng.lognormvariate(0.0, 0.7) for _ in range(n)]
        populations = allocate_exactly(region.population, sizes)
        for j in range(n):
            spread = 18.0 if region.climate == "urban" else 45.0
            x = min(max(region.center_x_km + rng.gauss(0.0, spread), 0.0), spec.map_width_km)
            y = min(max(region.center_y_km + rng.gauss(0.0, spread), 0.0), spec.map_height_km)
            city_pop = populations[j]
            region.cities.append(
                City(
                    city_id=entity_id("CITY", region.region_id, "city", j),
                    name=_make_name(rng, used_names),
                    region_id=region.region_id,
                    x_km=round(x, 3),
                    y_km=round(y, 3),
                    population=city_pop,
                )
            )
