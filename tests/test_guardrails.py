"""Input-bound guardrail tests (spec §4).

The spec requires coordinate-range validation plus caps on ``minutes``,
``categories`` and ``sites``, so that one tool call cannot fan out into
unbounded load on the free public upstreams (Nominatim policy attributes that
load to our ``User-Agent``).

Every bound must reject at the MCP tool boundary — *before* an upstream request
is spent. Each test therefore points the server at an unreachable host: a
``ValidationError`` proves the guardrail rejected first, whereas a connection
error would prove the request escaped to the network.
"""

from __future__ import annotations

import pytest
from fastmcp.exceptions import ValidationError

from open_reach_mcp.config import Settings
from open_reach_mcp.models import MAX_CATEGORIES, MAX_MINUTES, MAX_SITES
from open_reach_mcp.server import build_server

UNREACHABLE = "http://127.0.0.1:1"

KL = {"lat": 3.15, "lon": 101.71}


def _server():
    """A server whose upstreams are unreachable, so any escaped call fails loudly."""
    return build_server(
        settings=Settings(
            nominatim_base_url=UNREACHABLE,
            overpass_base_url=UNREACHABLE,
            osrm_base_url=UNREACHABLE,
            rate_limit_min_interval_seconds=0.0,
        )
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lat,lon",
    [
        (999.0, 101.71),
        (-999.0, 101.71),
        (90.5, 101.71),
        (3.15, 999.0),
        (3.15, -180.5),
    ],
)
async def test_out_of_range_coordinates_rejected(lat: float, lon: float) -> None:
    """Coordinates outside WGS84 range must be refused, not forwarded upstream."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool("isochrone", {"lat": lat, "lon": lon, "mode": "walk", "minutes": 10})


@pytest.mark.asyncio
async def test_minutes_above_cap_rejected() -> None:
    """A huge time budget would expand the bbox and hammer Overpass."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool("isochrone", {**KL, "mode": "walk", "minutes": MAX_MINUTES + 1})


@pytest.mark.asyncio
@pytest.mark.parametrize("minutes", [0, -5])
async def test_non_positive_minutes_rejected(minutes: int) -> None:
    """A zero/negative budget is a guaranteed-empty result; don't spend a call on it."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool("isochrone", {**KL, "mode": "walk", "minutes": minutes})


@pytest.mark.asyncio
async def test_categories_above_cap_rejected() -> None:
    """Duplicates past the enum cardinality add no information, only query bloat."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool(
            "catchment_pois",
            {
                **KL,
                "minutes": 10,
                "mode": "walk",
                "categories": ["cafe"] * (MAX_CATEGORIES + 1),
            },
        )


@pytest.mark.asyncio
async def test_sites_above_cap_rejected() -> None:
    """Each site costs ~3 upstream calls, so an unbounded list is the worst vector."""
    mcp = _server()
    sites = [{"name": f"s{i}", "lat": 3.15, "lon": 101.71} for i in range(MAX_SITES + 1)]
    with pytest.raises(ValidationError):
        await mcp.call_tool("compare_sites", {"sites": sites, "minutes": 10, "mode": "walk"})


@pytest.mark.asyncio
async def test_empty_sites_rejected() -> None:
    """Ranking nothing is a caller error, not an empty success."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool("compare_sites", {"sites": [], "minutes": 10, "mode": "walk"})


@pytest.mark.asyncio
async def test_site_coordinates_validated_inside_list() -> None:
    """Bounds must hold for nested site objects, not just top-level scalars."""
    mcp = _server()
    with pytest.raises(ValidationError):
        await mcp.call_tool(
            "compare_sites",
            {
                "sites": [{"name": "bad", "lat": 999.0, "lon": 101.71}],
                "minutes": 10,
                "mode": "walk",
            },
        )


@pytest.mark.asyncio
async def test_schema_advertises_bounds_to_the_client_model() -> None:
    """The JSON schema is the prompt surface: the model must see the limits.

    Enforcement alone is not enough — an unadvertised bound just produces a
    confusing tool error instead of steering the caller to a valid value.
    """
    mcp = _server()
    tools = {t.name: t.parameters for t in await mcp.list_tools()}

    minutes = tools["isochrone"]["properties"]["minutes"]
    assert minutes["maximum"] == MAX_MINUTES
    assert minutes["minimum"] == 1

    lat = tools["isochrone"]["properties"]["lat"]
    assert lat["minimum"] == -90
    assert lat["maximum"] == 90

    assert tools["catchment_pois"]["properties"]["categories"]["maxItems"] == MAX_CATEGORIES

    sites = tools["compare_sites"]["properties"]["sites"]
    assert sites["maxItems"] == MAX_SITES
    assert sites["minItems"] == 1
