"""Tool orchestration: glue between upstream clients, scoring, and comparison.

These functions are thin — they fetch upstream data, hand it to the pure compute
modules, and return typed models. They take a :class:`ServerContext` so callers
(HTTP tests, the MCP server) inject whichever clients they want.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass

from open_reach_mcp.clients.nominatim import NominatimClient
from open_reach_mcp.clients.osrm import OSRMClient
from open_reach_mcp.clients.overpass import OverpassClient
from open_reach_mcp.comparison import SiteScore, rank_sites
from open_reach_mcp.enums import AmenityEnum
from open_reach_mcp.geo import haversine_m
from open_reach_mcp.models import (
    CatchmentPOIsResult,
    CategoryCount,
    CompareSitesResult,
    GeoPoint,
    IsochroneResult,
    ScoreWeights,
    SiteInput,
    SiteReachScoreResult,
)
from open_reach_mcp.scoring import CatchmentInputs, POISample, ScoreBreakdown
from open_reach_mcp.scoring import site_reach_score as score_impl

DEFAULT_SCORE_CATEGORIES: list[AmenityEnum] = [
    AmenityEnum.cafe,
    AmenityEnum.restaurant,
    AmenityEnum.retail,
    AmenityEnum.transit,
]


@dataclass
class ServerContext:
    """Bundle of upstream clients injected into every tool."""

    nominatim: NominatimClient
    osrm: OSRMClient
    overpass: OverpassClient

    async def aclose(self) -> None:
        await self.nominatim.aclose()
        await self.osrm.aclose()
        await self.overpass.aclose()


def _group_by_category(categories_in_order: list[str]) -> list[CategoryCount]:
    counts = Counter(categories_in_order)
    return [CategoryCount(category=cat, count=counts[cat]) for cat in sorted(counts)]


async def geocode(ctx: ServerContext, query: str) -> GeoPoint:
    return await ctx.nominatim.geocode(query)


async def reverse_geocode(ctx: ServerContext, lat: float, lon: float) -> str:
    return await ctx.nominatim.reverse_geocode(lat, lon)


async def isochrone(
    ctx: ServerContext, lat: float, lon: float, mode: str, minutes: int
) -> IsochroneResult:
    return await ctx.osrm.isochrone(lat, lon, mode, minutes)


async def catchment_pois(
    ctx: ServerContext,
    lat: float,
    lon: float,
    minutes: int,
    mode: str,
    categories: list[AmenityEnum],
) -> CatchmentPOIsResult:
    iso = await ctx.osrm.isochrone(lat, lon, mode, minutes)
    pois = await ctx.overpass.pois_in_polygon(iso.polygon, categories)
    by_category = _group_by_category([p.category for p in pois])
    return CatchmentPOIsResult(
        lat=lat, lon=lon, mode=mode, minutes=minutes, total=len(pois), by_category=by_category
    )


async def site_reach_score(
    ctx: ServerContext,
    lat: float,
    lon: float,
    minutes: int,
    mode: str,
    weights: ScoreWeights | None = None,
    categories: list[AmenityEnum] | None = None,
) -> SiteReachScoreResult:
    cats = categories if categories is not None else DEFAULT_SCORE_CATEGORIES
    iso = await ctx.osrm.isochrone(lat, lon, mode, minutes)
    pois = await ctx.overpass.pois_in_polygon(iso.polygon, cats)
    junction_count = await ctx.overpass.junction_count(iso.polygon)

    samples = [
        POISample(category=p.category, distance_m=haversine_m(lat, lon, p.lat, p.lon)) for p in pois
    ]
    inputs = CatchmentInputs(
        pois=samples, junction_count=junction_count, area_m2=iso.area_m2, minutes=minutes
    )
    breakdown: ScoreBreakdown = score_impl(inputs, weights)
    return SiteReachScoreResult(
        lat=lat,
        lon=lon,
        mode=mode,
        minutes=minutes,
        score=breakdown.score,
        breakdown=breakdown.breakdown,
    )


async def compare_sites(
    ctx: ServerContext,
    sites: list[SiteInput],
    minutes: int,
    mode: str,
    weights: ScoreWeights | None = None,
    categories: list[AmenityEnum] | None = None,
) -> CompareSitesResult:
    if not sites:
        raise ValueError("compare_sites requires at least one site.")

    async def _score_one(site: SiteInput) -> tuple[SiteScore | None, str | None]:
        # Catch per-site failures so one flaky upstream degrades the batch
        # gracefully instead of aborting it. Returns (score, None) or (None, warning).
        try:
            result = await site_reach_score(
                ctx, site.lat, site.lon, minutes, mode, weights, categories
            )
        except Exception as exc:  # noqa: BLE001 - intentional graceful degradation
            label = site.name or f"({site.lat},{site.lon})"
            return None, f"{label}: {type(exc).__name__}: {exc}"
        return (
            SiteScore(
                name=site.name,
                lat=site.lat,
                lon=site.lon,
                score_breakdown=ScoreBreakdown(result.score, result.breakdown),
            ),
            None,
        )

    # Sites are independent — score concurrently. The shared per-host rate limiter
    # still serializes calls to the same upstream host.
    pairs = await asyncio.gather(*[_score_one(s) for s in sites])
    scored = [sc for sc, _warning in pairs if sc is not None]
    warnings = [w for _sc, w in pairs if w is not None]

    ranked = rank_sites(scored) if scored else []
    return CompareSitesResult(mode=mode, minutes=minutes, sites=ranked, warnings=warnings)
