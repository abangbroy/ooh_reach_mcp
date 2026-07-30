"""FastMCP server definition for Open Reach.

``build_server(ctx=None)`` constructs the FastMCP instance, wires all six tools
plus a ``ping`` health tool, and returns it. With no ``ctx`` it builds real
upstream clients from settings (the stdio entry point). Tests inject a custom
:class:`tools.ServerContext` (real clients behind respx, or stubs).
"""

from __future__ import annotations

from fastmcp import FastMCP

from open_reach_mcp import tools as T
from open_reach_mcp.cache import RateLimiter, TTLCacheWrapper
from open_reach_mcp.clients.nominatim import NominatimClient
from open_reach_mcp.clients.osrm import OSRMClient
from open_reach_mcp.clients.overpass import OverpassClient
from open_reach_mcp.config import Settings, get_settings
from open_reach_mcp.enums import ModeEnum
from open_reach_mcp.models import (
    CatchmentPOIsResult,
    CategoryList,
    CompareSitesResult,
    GeoPoint,
    IsochroneResult,
    Latitude,
    Longitude,
    Minutes,
    ScoreWeights,
    SiteList,
    SiteReachScoreResult,
)
from open_reach_mcp.tools import ServerContext


def _default_context(settings: Settings) -> ServerContext:
    # One shared cache + rate limiter across all upstreams. The rate limiter is
    # per-host internally, so different upstreams are spaced independently.
    cache = TTLCacheWrapper(settings.cache_maxsize, settings.cache_ttl_seconds)
    rate_limiter = RateLimiter(settings.rate_limit_min_interval_seconds)
    return ServerContext(
        nominatim=NominatimClient(
            settings.nominatim_base_url,
            settings.user_agent,
            timeout=settings.http_timeout_seconds,
            cache=cache,
            rate_limiter=rate_limiter,
        ),
        osrm=OSRMClient(
            settings.osrm_base_url,
            timeout=settings.http_timeout_seconds,
            cache=cache,
            rate_limiter=rate_limiter,
        ),
        overpass=OverpassClient(
            settings.overpass_base_url,
            settings.user_agent,
            timeout=settings.http_timeout_seconds,
            cache=cache,
            rate_limiter=rate_limiter,
        ),
    )


def build_server(ctx: ServerContext | None = None, *, settings: Settings | None = None) -> FastMCP:
    """Construct the FastMCP server with all tools registered."""
    if ctx is None:
        ctx = _default_context(settings or get_settings())

    mcp: FastMCP = FastMCP("open-reach-mcp")

    @mcp.tool
    def ping() -> dict[str, str]:
        """Health-check tool.

        Returns ``{"status": "ok"}`` so any MCP client can confirm reachability.

        Example:
            ping() -> {"status": "ok"}
        """
        return {"status": "ok"}

    @mcp.tool
    async def geocode(query: str) -> GeoPoint:
        """Forward geocode a place name to a WGS84 coordinate (decimal degrees).

        Units: latitude/longitude in decimal degrees.
        Example: geocode(query="KLCC") -> GeoPoint(lat=3.1579, lon=101.7116)
        """
        return await T.geocode(ctx, query)

    @mcp.tool
    async def reverse_geocode(lat: Latitude, lon: Longitude) -> str:
        """Reverse geocode a coordinate to a human-readable address.

        Units: lat/lon in decimal degrees; returns a display-name string.
        Example: reverse_geocode(lat=3.15, lon=101.71) -> "Bukit Bintang, ..."
        """
        return await T.reverse_geocode(ctx, lat, lon)

    @mcp.tool
    async def isochrone(
        lat: Latitude, lon: Longitude, mode: ModeEnum, minutes: Minutes
    ) -> IsochroneResult:
        """Reachable-area polygon within a travel-time budget.

        Units: lat/lon in decimal degrees; ``minutes`` in minutes (1-120);
        polygon ring as ``[lon, lat]`` pairs; ``area_m2`` in square metres.
        Example: isochrone(lat=3.15, lon=101.71, mode="walk", minutes=10)
        """
        return await T.isochrone(ctx, lat, lon, mode.value, minutes)

    @mcp.tool
    async def catchment_pois(
        lat: Latitude,
        lon: Longitude,
        minutes: Minutes,
        mode: ModeEnum,
        categories: CategoryList,
    ) -> CatchmentPOIsResult:
        """Points of interest inside a site's catchment, grouped by category.

        Units: lat/lon decimal degrees; ``minutes`` minutes. ``categories`` is
        enum-constrained (no free-text queries).
        Example: catchment_pois(lat=3.15, lon=101.71, minutes=10, mode="walk",
                                categories=["cafe","retail"])
        """
        return await T.catchment_pois(ctx, lat, lon, minutes, mode.value, categories)

    @mcp.tool
    async def site_reach_score(
        lat: Latitude,
        lon: Longitude,
        minutes: Minutes,
        mode: ModeEnum,
        weights: ScoreWeights | None = None,
        categories: CategoryList | None = None,
    ) -> SiteReachScoreResult:
        """Composite reach score in [0, 1] for a single OOH site.

        Combines gravity-weighted POI density, junction density, and category
        diversity (public urban-analytics methodology). Returns the score plus an
        auditable breakdown.
        Units: lat/lon decimal degrees; ``minutes`` minutes; ``score`` unitless [0,1].
        Example: site_reach_score(lat=3.15, lon=101.71, minutes=10, mode="walk")
        """
        return await T.site_reach_score(ctx, lat, lon, minutes, mode.value, weights, categories)

    @mcp.tool
    async def compare_sites(
        sites: SiteList,
        minutes: Minutes,
        mode: ModeEnum,
        weights: ScoreWeights | None = None,
        categories: CategoryList | None = None,
    ) -> CompareSitesResult:
        """Rank candidate sites by reach score (server-side, deterministic).

        Ranking is computed here, not by the client model. Tie-break chain:
        score desc, POI density desc, category diversity desc, name asc.
        Units: lat/lon decimal degrees; ``minutes`` minutes.
        Example: compare_sites(sites=[{"name":"KLCC","lat":3.16,"lon":101.71},
                                      {"name":"Bukit Bintang","lat":3.15,"lon":101.72}],
                               minutes=10, mode="walk")
        """
        return await T.compare_sites(ctx, sites, minutes, mode.value, weights, categories)

    return mcp


# Default server instance for the stdio entry point.
mcp: FastMCP = build_server()
