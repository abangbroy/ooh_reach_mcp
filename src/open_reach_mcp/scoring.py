"""site_reach_score arithmetic — the project's primary correctness gate.

This module is PURE: no I/O, no upstream clients, no fastmcp/httpx imports.
Every function takes plain data and returns plain data so the whole surface is
trivially unit-testable with exact-match assertions.

Methodology (PUBLIC urban-analytics literature only — NOT proprietary):

* **Gravity-model catchment accessibility** (Hansen, 1959; classic spatial
  interaction). Each POI contributes ``exp(-d / D)`` where ``d`` is its distance
  from the candidate site and ``D`` a pedestrian decay constant. This is the
  standard public accessibility-weighting approach.
* **Walkability-style density indices.** POI density and road-junction density
  per square kilometre are normalized against public reference benchmarks
  ("dense urban catchment" anchors) to land each sub-score in ``[0, 1]``.
* **Category mix diversity** via normalized Shannon entropy, used in public
  walkability work as a proxy for amenity variety.

The composite is a convex combination of the three normalized sub-scores with
caller-supplied (or default) weights, normalized to sum to 1. Every constant
below is a documented, tunable normalization anchor — not a proprietary
threshold.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from open_reach_mcp.models import ScoreWeights

# --- public reference benchmarks for min-max normalization ----------------
# Values reflect a "dense urban catchment" reference point. Tunable; not
# derived from any proprietary source.
REFERENCE_POI_DENSITY_PER_KM2 = 50.0
REFERENCE_JUNCTION_DENSITY_PER_KM2 = 60.0

# Gravity-model decay distance (metres). Pedestrian accessibility decays
# ~exponentially with network distance; 300 m is a conservative walk decay.
GRAVITY_DECAY_METERS = 300.0

_SQ_METRES_PER_SQ_KM = 1_000_000.0


@dataclass(frozen=True)
class POISample:
    """A single POI for scoring. ``distance_m`` is its distance from the site.

    ``distance_m=None`` means "at the site centroid" and is weighted as 1.0.
    """

    category: str
    distance_m: float | None = None


@dataclass(frozen=True)
class CatchmentInputs:
    """Plain-data inputs for the composite score."""

    pois: list[POISample]
    junction_count: int
    area_m2: float
    minutes: int


@dataclass(frozen=True)
class ScoreBreakdown:
    """Composite score plus the auditable breakdown."""

    score: float
    breakdown: dict[str, float | dict | list] = field(default_factory=dict)


def _area_km2(area_m2: float) -> float:
    return area_m2 / _SQ_METRES_PER_SQ_KM


def category_counts(pois: list[POISample]) -> dict[str, int]:
    """Count POIs per category."""
    counts: dict[str, int] = {}
    for poi in pois:
        counts[poi.category] = counts.get(poi.category, 0) + 1
    return counts


def poi_density(count: int, area_m2: float) -> float:
    """Raw POI density: count per square kilometre. Zero when area is zero."""
    area = _area_km2(area_m2)
    if area <= 0:
        return 0.0
    return count / area


def junction_density(junction_count: int, area_m2: float) -> float:
    """Road-junction density: count per square kilometre. Zero when area is zero."""
    area = _area_km2(area_m2)
    if area <= 0:
        return 0.0
    return junction_count / area


def category_diversity(counts: dict[str, int]) -> float:
    """Normalized Shannon entropy of the category mix in ``[0, 1]``.

    ``0`` => single category; ``1`` => uniform spread across the observed
    categories. Public walkability literature uses category-mix entropy as a
    proxy for amenity variety.
    """
    total = sum(counts.values())
    if total <= 0:
        return 0.0
    n = len(counts)
    if n <= 1:
        return 0.0
    entropy = -sum((c / total) * math.log(c / total) for c in counts.values() if c > 0)
    return entropy / math.log(n)


def gravity_weight(poi: POISample, decay_m: float = GRAVITY_DECAY_METERS) -> float:
    """Hansen gravity-model weight in ``(0, 1]``; ``1.0`` at distance 0."""
    if poi.distance_m is None:
        return 1.0
    if poi.distance_m < 0:
        return 0.0
    return math.exp(-poi.distance_m / decay_m)


def gravity_weighted_density(
    pois: list[POISample], area_m2: float, decay_m: float = GRAVITY_DECAY_METERS
) -> float:
    """Gravity-model accessibility density: sum of weights per square kilometre."""
    weight = sum(gravity_weight(poi, decay_m) for poi in pois)
    area = _area_km2(area_m2)
    if area <= 0:
        return 0.0
    return weight / area


def _normalize(value: float, reference: float) -> float:
    """Normalize ``value`` against a reference max, clamped to ``[0, 1]``."""
    if reference <= 0:
        return 0.0
    return max(0.0, min(1.0, value / reference))


def normalize_weights(weights: ScoreWeights) -> tuple[float, float, float]:
    """Normalize a ``ScoreWeights`` to a sum-to-1 tuple.

    Falls back to a uniform ``(1/3, 1/3, 1/3)`` split when all weights are zero.
    """
    total = weights.poi_density + weights.junction_density + weights.category_diversity
    if total <= 0:
        return (1 / 3, 1 / 3, 1 / 3)
    return (
        weights.poi_density / total,
        weights.junction_density / total,
        weights.category_diversity / total,
    )


def site_reach_score(
    inputs: CatchmentInputs, weights: ScoreWeights | None = None
) -> ScoreBreakdown:
    """Compute the composite site reach score in ``[0, 1]`` with a full breakdown."""
    w = weights if weights is not None else ScoreWeights()
    w_poi, w_junction, w_diversity = normalize_weights(w)

    counts = category_counts(inputs.pois)
    poi_total = sum(counts.values())

    poi_raw = gravity_weighted_density(inputs.pois, inputs.area_m2)
    junction_raw = junction_density(inputs.junction_count, inputs.area_m2)

    poi_score = _normalize(poi_raw, REFERENCE_POI_DENSITY_PER_KM2)
    junction_score = _normalize(junction_raw, REFERENCE_JUNCTION_DENSITY_PER_KM2)
    diversity_score = category_diversity(counts)

    score = w_poi * poi_score + w_junction * junction_score + w_diversity * diversity_score
    # Guard against tiny float drift beyond [0, 1].
    score = max(0.0, min(1.0, score))

    breakdown: dict[str, float | dict | list] = {
        "poi_density_raw": poi_raw,
        "poi_density_score": poi_score,
        "junction_density_raw": junction_raw,
        "junction_density_score": junction_score,
        "category_diversity_score": diversity_score,
        "weights": {
            "poi_density": w_poi,
            "junction_density": w_junction,
            "category_diversity": w_diversity,
        },
        "raw": {
            "poi_total": poi_total,
            "junction_count": inputs.junction_count,
            "area_m2": inputs.area_m2,
            "minutes": inputs.minutes,
            "category_counts": counts,
        },
    }
    return ScoreBreakdown(score=score, breakdown=breakdown)
