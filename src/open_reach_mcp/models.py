"""Pydantic v2 schemas (typed tool I/O contracts).

Coordinate-range, cap, and enum-category guardrails live here so every tool
inherits them automatically via FastMCP's schema generation.

The ``Annotated`` aliases below are the input guardrails (spec §4). They must be
used on the tool signatures in ``server.py``, not only on the result models —
a bound that exists only on a result rejects *after* the upstream call has
already been spent, which defeats the point.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from open_reach_mcp.enums import AmenityEnum

# --- Input bounds (spec §4) -------------------------------------------------
# Upper bounds stop one tool call from fanning out into unbounded load on the
# free public upstreams. Nominatim's usage policy attributes that load to our
# User-Agent, so an unbounded published server spends our reputation, not just
# our latency budget.
MAX_MINUTES = 120  # a 2-hour walk catchment already spans ~10 km
MAX_CATEGORIES = 9  # == len(AmenityEnum); duplicates add no information
MAX_SITES = 10  # ~3 upstream calls each, serialized at ~1 req/s

Latitude = Annotated[
    float, Field(ge=-90, le=90, description="Latitude in decimal degrees [-90, 90].")
]
Longitude = Annotated[
    float, Field(ge=-180, le=180, description="Longitude in decimal degrees [-180, 180].")
]
Minutes = Annotated[
    int,
    Field(
        ge=1,
        le=MAX_MINUTES,
        description=f"Travel-time budget in minutes (1-{MAX_MINUTES}).",
    ),
]
CategoryList = Annotated[
    list[AmenityEnum],
    Field(
        max_length=MAX_CATEGORIES,
        description=f"POI categories to count (enum-constrained, max {MAX_CATEGORIES}).",
    ),
]


class GeoPoint(BaseModel):
    """A WGS84 coordinate."""

    model_config = ConfigDict(extra="forbid")

    lat: Latitude
    lon: Longitude


class SiteInput(GeoPoint):
    """A candidate site for multi-site comparison."""

    name: str | None = Field(default=None, description="Optional human-readable site label.")


SiteList = Annotated[
    list[SiteInput],
    Field(
        min_length=1,
        max_length=MAX_SITES,
        description=f"Candidate sites to rank (1-{MAX_SITES}).",
    ),
]


class ScoreWeights(BaseModel):
    """Weights for the composite reach score. Normalized to sum to 1 at use time.

    Defaults favour POI density (0.6), the strongest pedestrian-catchment signal,
    then junction density and category diversity.
    """

    model_config = ConfigDict(extra="forbid")

    poi_density: float = Field(default=0.6, ge=0.0, description="Weight for POI density sub-score.")
    junction_density: float = Field(
        default=0.2, ge=0.0, description="Weight for road-junction density sub-score."
    )
    category_diversity: float = Field(
        default=0.2, ge=0.0, description="Weight for category-mix diversity sub-score."
    )


class CategoryCount(BaseModel):
    """Count of POIs in a single category."""

    model_config = ConfigDict(extra="forbid")

    category: str
    count: int = Field(..., ge=0)


class POI(BaseModel):
    """A single point of interest inside a catchment."""

    model_config = ConfigDict(extra="forbid")

    lat: Latitude
    lon: Longitude
    category: str
    name: str | None = None


class IsochroneResult(GeoPoint):
    """Reachable area polygon within a time budget.

    ``polygon`` is a list of ``[lon, lat]`` rings (GeoJSON-like order); ``area_m2``
    is the spherical polygon area in square meters.
    """

    mode: str
    minutes: int = Field(..., ge=0)
    polygon: list[list[float]]
    area_m2: float = Field(..., ge=0.0)


class CatchmentPOIsResult(GeoPoint):
    """POIs inside a site's catchment, grouped by category."""

    mode: str
    minutes: int = Field(..., ge=0)
    total: int = Field(..., ge=0)
    by_category: list[CategoryCount]


class SiteReachScoreResult(GeoPoint):
    """Composite reach score for a single site.

    ``score`` is in ``[0, 1]``; ``breakdown`` exposes the weighted sub-scores and
    raw inputs so the ranking is fully auditable.
    """

    mode: str
    minutes: int = Field(..., ge=0)
    score: float = Field(..., ge=0.0, le=1.0)
    breakdown: dict[str, float | dict | list]


class RankedSite(SiteInput):
    """A site plus its computed score and deterministic rank (1 = best)."""

    score: float = Field(..., ge=0.0, le=1.0)
    rank: int = Field(..., ge=1)
    breakdown: dict[str, float | dict | list]


class CompareSitesResult(BaseModel):
    """Ranked result of comparing candidate sites."""

    model_config = ConfigDict(extra="forbid")

    mode: str
    minutes: int = Field(..., ge=0)
    sites: list[RankedSite]
    warnings: list[str] = Field(
        default_factory=list,
        description="Per-site failures (after retries) that were excluded from ranking.",
    )
