"""Tests for the MCP tools layer.

Per-tool happy paths use real clients behind respx (end-to-end HTTP). The
3-site comparison demo uses stub clients so the per-site data — and therefore
the ranking — is fully deterministic.
"""

from __future__ import annotations

from collections.abc import Iterable

import httpx
import pytest
import respx

from open_reach_mcp import tools as T
from open_reach_mcp.clients.nominatim import NominatimClient
from open_reach_mcp.clients.osrm import OSRMClient
from open_reach_mcp.clients.overpass import OverpassClient
from open_reach_mcp.enums import AmenityEnum
from open_reach_mcp.models import POI, IsochroneResult, SiteInput
from open_reach_mcp.server import build_server
from open_reach_mcp.tools import ServerContext

NOM = "https://nominatim.example.com"
OSRM = "https://osrm.example.com"
OV = "https://overpass.example.com"


@pytest.fixture
async def ctx() -> Iterable[ServerContext]:
    c = ServerContext(
        nominatim=NominatimClient(NOM, "test", timeout=5.0),
        osrm=OSRMClient(
            OSRM, timeout=5.0, bearings=[0.0, 90.0, 180.0, 270.0], radius_levels=(1.0,)
        ),
        overpass=OverpassClient(OV, "test", timeout=5.0),
    )
    yield c
    await c.aclose()


# --- build_server registration --------------------------------------------


async def test_build_server_registers_all_tools() -> None:
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass({}))
    server = build_server(ctx=ctx)
    names = {t.name for t in await server.list_tools()}
    assert names == {
        "ping",
        "geocode",
        "reverse_geocode",
        "isochrone",
        "catchment_pois",
        "site_reach_score",
        "compare_sites",
    }


# --- per-tool happy paths (respx) -----------------------------------------


@respx.mock
async def test_tool_geocode(ctx: ServerContext) -> None:
    respx.get(f"{NOM}/search").respond(200, json=[{"lat": "3.15", "lon": "101.71"}])
    point = await T.geocode(ctx, "KLCC")
    assert point.lat == pytest.approx(3.15)
    assert point.lon == pytest.approx(101.71)


@respx.mock
async def test_tool_reverse_geocode(ctx: ServerContext) -> None:
    respx.get(f"{NOM}/reverse").respond(200, json={"display_name": "Somewhere, KL"})
    assert await T.reverse_geocode(ctx, 3.15, 101.71) == "Somewhere, KL"


@respx.mock
async def test_tool_isochrone(ctx: ServerContext) -> None:
    respx.route(url__startswith=f"{OSRM}/table/v1").respond(
        200, json={"durations": [[0.0, 300.0, 300.0, 300.0, 300.0]]}
    )
    iso = await T.isochrone(ctx, 3.15, 101.71, "walk", 10)
    assert iso.area_m2 > 0
    assert iso.mode == "walk"


@respx.mock
async def test_tool_catchment_pois(ctx: ServerContext) -> None:
    respx.route(url__startswith=f"{OSRM}/table/v1").respond(
        200, json={"durations": [[0.0, 1.0, 1.0, 1.0, 1.0]]}
    )
    respx.post(f"{OV}/api/interpreter").respond(
        200,
        json={
            "elements": [
                {
                    "type": "node",
                    "lat": 3.15,
                    "lon": 101.71,
                    "tags": {"amenity": "cafe", "name": "X"},
                },
                {"type": "node", "lat": 3.1501, "lon": 101.7101, "tags": {"amenity": "cafe"}},
            ]
        },
    )
    result = await T.catchment_pois(ctx, 3.15, 101.71, 10, "walk", [AmenityEnum.cafe])
    assert result.total == 2
    assert result.by_category[0].category == "cafe"
    assert result.by_category[0].count == 2


def _overpass_side_effect(junction_count: int, poi_specs: list[tuple[str, int]]) -> object:
    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        if "traffic_signals" in body or "level_crossing" in body:
            els = [
                {"type": "node", "lat": 3.15, "lon": 101.71, "tags": {"highway": "traffic_signals"}}
                for _ in range(junction_count)
            ]
            return httpx.Response(200, json={"elements": els})
        elements = []
        for amenity, n in poi_specs:
            for _ in range(n):
                elements.append(
                    {"type": "node", "lat": 3.15, "lon": 101.71, "tags": {"amenity": amenity}}
                )
        return httpx.Response(200, json={"elements": elements})

    return handler


@respx.mock
async def test_tool_site_reach_score(ctx: ServerContext) -> None:
    respx.route(url__startswith=f"{OSRM}/table/v1").respond(
        200, json={"durations": [[0.0, 1.0, 1.0, 1.0, 1.0]]}
    )
    respx.post(f"{OV}/api/interpreter").mock(
        side_effect=_overpass_side_effect(
            junction_count=30, poi_specs=[("cafe", 20), ("restaurant", 10)]
        )
    )
    result = await T.site_reach_score(ctx, 3.15, 101.71, 10, "walk")
    assert 0.0 <= result.score <= 1.0
    assert result.breakdown["raw"]["poi_total"] == 30
    assert result.breakdown["raw"]["junction_count"] == 30


@respx.mock
async def test_geocode_dispatched_through_mcp(ctx: ServerContext) -> None:
    respx.get(f"{NOM}/search").respond(200, json=[{"lat": "3.15", "lon": "101.71"}])
    server = build_server(ctx=ctx)
    result = await server.call_tool("geocode", {"query": "KLCC"})
    assert result.structured_content["lat"] == pytest.approx(3.15)


@respx.mock
async def test_remaining_tools_dispatched_through_mcp(ctx: ServerContext) -> None:
    respx.get(f"{NOM}/reverse").respond(200, json={"display_name": "X"})
    respx.route(url__startswith=f"{OSRM}/table/v1").respond(
        200, json={"durations": [[0.0, 1.0, 1.0, 1.0, 1.0]]}
    )
    respx.post(f"{OV}/api/interpreter").mock(side_effect=_overpass_side_effect(10, [("cafe", 5)]))
    server = build_server(ctx=ctx)

    rev = await server.call_tool("reverse_geocode", {"lat": 3.15, "lon": 101.71})
    assert rev.is_error is False

    iso = await server.call_tool(
        "isochrone", {"lat": 3.15, "lon": 101.71, "mode": "walk", "minutes": 10}
    )
    assert iso.structured_content["area_m2"] >= 0

    cp = await server.call_tool(
        "catchment_pois",
        {"lat": 3.15, "lon": 101.71, "minutes": 10, "mode": "walk", "categories": ["cafe"]},
    )
    assert cp.structured_content["total"] == 5

    srs = await server.call_tool(
        "site_reach_score", {"lat": 3.15, "lon": 101.71, "minutes": 10, "mode": "walk"}
    )
    assert 0.0 <= srs.structured_content["score"] <= 1.0


async def test_compare_sites_dispatched_through_mcp() -> None:
    data = {
        3.15: (50, {"cafe": 10, "retail": 10}),
        3.17: (20, {"cafe": 5, "retail": 5}),
    }
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass(data))
    server = build_server(ctx=ctx)
    result = await server.call_tool(
        "compare_sites",
        {
            "sites": [
                {"name": "A", "lat": 3.15, "lon": 101.71},
                {"name": "B", "lat": 3.17, "lon": 101.71},
            ],
            "minutes": 10,
            "mode": "walk",
        },
    )
    assert result.structured_content["sites"][0]["name"] == "A"
    assert result.structured_content["sites"][0]["rank"] == 1


# --- compare_sites demo (deterministic stubs) -----------------------------


class _StubNominatim:
    async def aclose(self) -> None:
        pass


class _StubOSRM:
    async def aclose(self) -> None:
        pass

    async def isochrone(self, lat: float, lon: float, mode: str, minutes: int) -> IsochroneResult:
        # Small ring centred on the site; area = 1 km^2 for predictable density.
        ring = [
            [lon - 0.005, lat - 0.005],
            [lon + 0.005, lat - 0.005],
            [lon + 0.005, lat + 0.005],
            [lon - 0.005, lat + 0.005],
        ]
        return IsochroneResult(
            lat=lat, lon=lon, mode=mode, minutes=minutes, polygon=ring, area_m2=1_000_000.0
        )


class _StubOverpass:
    """Returns per-site canned POI/junction counts keyed by ring-centroid latitude."""

    def __init__(self, data: dict[float, tuple[int, dict[str, int]]]) -> None:
        self._data = {round(k, 2): v for k, v in data.items()}

    async def aclose(self) -> None:
        pass

    async def junction_count(self, ring: list[list[float]]) -> int:
        return self._lookup(ring)[0]

    async def pois_in_polygon(
        self, ring: list[list[float]], categories: list[AmenityEnum]
    ) -> list[POI]:
        _j, counts = self._lookup(ring)
        clat = sum(p[1] for p in ring) / len(ring)
        clon = sum(p[0] for p in ring) / len(ring)
        pois: list[POI] = []
        for category, n in counts.items():
            for _ in range(n):
                pois.append(POI(lat=clat, lon=clon, category=category))
        return pois

    def _lookup(self, ring: list[list[float]]) -> tuple[int, dict[str, int]]:
        clat = round(sum(p[1] for p in ring) / len(ring), 2)
        return self._data[clat]


async def test_compare_sites_demo_scenario() -> None:
    # Bukit Bintang > KLCC > Mont Kiara (brainstorm demo).
    data = {
        3.15: (50, {"cafe": 12, "restaurant": 10, "retail": 10, "transit": 8}),  # Bukit Bintang
        3.17: (30, {"cafe": 8, "restaurant": 6, "retail": 4, "transit": 2}),  # KLCC
        3.20: (10, {"cafe": 2, "retail": 2, "transit": 1}),  # Mont Kiara
    }
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass(data))
    sites = [
        SiteInput(name="Mont Kiara", lat=3.20, lon=101.71),
        SiteInput(name="Bukit Bintang", lat=3.15, lon=101.71),
        SiteInput(name="KLCC", lat=3.17, lon=101.71),
    ]
    result = await T.compare_sites(ctx, sites, minutes=10, mode="walk")
    assert [s.name for s in result.sites] == ["Bukit Bintang", "KLCC", "Mont Kiara"]
    assert [s.rank for s in result.sites] == [1, 2, 3]
    assert result.sites[0].score > result.sites[1].score > result.sites[2].score


async def test_compare_sites_empty_raises() -> None:
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass({}))
    with pytest.raises(ValueError):
        await T.compare_sites(ctx, [], minutes=10, mode="walk")


async def test_compare_sites_partial_when_one_site_fails() -> None:
    # Only Bukit Bintang is in the data map; KLCC's lookup raises KeyError -> warning.
    data = {3.15: (50, {"cafe": 10, "retail": 10})}
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass(data))
    result = await T.compare_sites(
        ctx,
        [
            SiteInput(name="Bukit Bintang", lat=3.15, lon=101.71),
            SiteInput(name="KLCC", lat=3.17, lon=101.71),
        ],
        minutes=10,
        mode="walk",
    )
    assert len(result.sites) == 1
    assert result.sites[0].name == "Bukit Bintang"
    assert result.sites[0].rank == 1
    assert len(result.warnings) == 1
    assert "KLCC" in result.warnings[0]


async def test_compare_sites_all_fail_returns_empty_with_warnings() -> None:
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass({}))
    result = await T.compare_sites(
        ctx,
        [
            SiteInput(name="A", lat=3.15, lon=101.71),
            SiteInput(name="B", lat=3.17, lon=101.71),
        ],
        minutes=10,
        mode="walk",
    )
    assert result.sites == []
    assert len(result.warnings) == 2
    assert "A" in result.warnings[0] and "B" in result.warnings[1]


async def test_compare_sites_demo_warnings_empty_on_success() -> None:
    data = {3.15: (50, {"cafe": 10, "retail": 10}), 3.17: (20, {"cafe": 5, "retail": 5})}
    ctx = ServerContext(nominatim=_StubNominatim(), osrm=_StubOSRM(), overpass=_StubOverpass(data))
    result = await T.compare_sites(
        ctx,
        [SiteInput(name="A", lat=3.15, lon=101.71), SiteInput(name="B", lat=3.17, lon=101.71)],
        minutes=10,
        mode="walk",
    )
    assert result.warnings == []
    assert len(result.sites) == 2
