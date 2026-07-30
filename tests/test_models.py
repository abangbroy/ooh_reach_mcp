"""Tests for enums, Pydantic models, and config.

Covers the coordinate-range + enum-category guardrails and default weights.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from open_reach_mcp import enums
from open_reach_mcp.config import Settings
from open_reach_mcp.models import (
    POI,
    CatchmentPOIsResult,
    CategoryCount,
    CompareSitesResult,
    GeoPoint,
    IsochroneResult,
    RankedSite,
    ScoreWeights,
    SiteInput,
    SiteReachScoreResult,
)

# --- enums -----------------------------------------------------------------


def test_mode_enum_values() -> None:
    assert {m.value for m in enums.ModeEnum} == {"walk", "drive", "transit"}


def test_amenity_enum_includes_core_categories() -> None:
    values = {a.value for a in enums.AmenityEnum}
    for required in (
        "cafe",
        "restaurant",
        "retail",
        "transit",
        "school",
        "attraction",
        "accommodation",
        "bank",
        "healthcare",
    ):
        assert required in values


def test_amenity_enum_rejects_free_text() -> None:
    with pytest.raises(ValueError):
        enums.AmenityEnum("malicious'--injection")


# --- GeoPoint coordinate guardrails ---------------------------------------


def test_geopoint_valid() -> None:
    p = GeoPoint(lat=3.1579, lon=101.7116)
    assert p.lat == pytest.approx(3.1579)
    assert p.lon == pytest.approx(101.7116)


@pytest.mark.parametrize("bad_lat", [-90.1, 90.1, 200])
def test_geopoint_rejects_invalid_latitude(bad_lat: float) -> None:
    with pytest.raises(ValidationError):
        GeoPoint(lat=bad_lat, lon=0.0)


@pytest.mark.parametrize("bad_lon", [-180.1, 180.1, 360])
def test_geopoint_rejects_invalid_longitude(bad_lon: float) -> None:
    with pytest.raises(ValidationError):
        GeoPoint(lat=0.0, lon=bad_lon)


# --- SiteInput -------------------------------------------------------------


def test_site_input_with_name() -> None:
    s = SiteInput(name="Bukit Bintang", lat=3.15, lon=101.71)
    assert s.name == "Bukit Bintang"
    assert s.lat == pytest.approx(3.15)


def test_site_input_rejects_bad_coords() -> None:
    with pytest.raises(ValidationError):
        SiteInput(name="x", lat=999, lon=0)


# --- ScoreWeights ----------------------------------------------------------


def test_score_weights_defaults() -> None:
    w = ScoreWeights()
    assert w.poi_density == pytest.approx(0.6)
    assert w.junction_density == pytest.approx(0.2)
    assert w.category_diversity == pytest.approx(0.2)


def test_score_weights_rejects_negative() -> None:
    with pytest.raises(ValidationError):
        ScoreWeights(poi_density=-0.1)


def test_score_weights_allows_custom() -> None:
    w = ScoreWeights(poi_density=1.0, junction_density=0.0, category_diversity=0.0)
    assert w.poi_density == pytest.approx(1.0)


# --- result models round-trip ---------------------------------------------


def test_isochrone_result() -> None:
    r = IsochroneResult(
        lat=3.15,
        lon=101.71,
        mode="walk",
        minutes=10,
        polygon=[[101.70, 3.14], [101.72, 3.14], [101.72, 3.16], [101.70, 3.16]],
        area_m2=500_000.0,
    )
    assert r.area_m2 == pytest.approx(500_000.0)
    assert r.mode == "walk"


def test_poi_model() -> None:
    poi = POI(lat=3.15, lon=101.71, category="cafe", name="X Cafe")
    assert poi.category == "cafe"
    assert poi.name == "X Cafe"


def test_catchment_pois_result() -> None:
    r = CatchmentPOIsResult(
        lat=3.15,
        lon=101.71,
        mode="walk",
        minutes=10,
        total=2,
        by_category=[CategoryCount(category="cafe", count=2)],
    )
    assert r.total == 2
    assert r.by_category[0].count == 2


def test_site_reach_score_result_clamps_score() -> None:
    r = SiteReachScoreResult(
        lat=3.15,
        lon=101.71,
        mode="walk",
        minutes=10,
        score=0.0,
        breakdown={},
    )
    assert 0.0 <= r.score <= 1.0


def test_compare_sites_result_ranking() -> None:
    sites = [
        RankedSite(name="A", lat=3.15, lon=101.71, score=0.9, rank=1, breakdown={}),
        RankedSite(name="B", lat=3.16, lon=101.72, score=0.4, rank=2, breakdown={}),
    ]
    r = CompareSitesResult(mode="walk", minutes=10, sites=sites)
    assert r.sites[0].rank == 1
    assert r.sites[0].score > r.sites[1].score


# --- config ----------------------------------------------------------------


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    # Clear any local .env interference.
    for key in ("NOMINATIM_BASE_URL", "OVERPASS_BASE_URL", "OSRM_BASE_URL", "USER_AGENT"):
        monkeypatch.delenv(key, raising=False)
    s = Settings(_env_file=None)
    assert s.nominatim_base_url.startswith("http")
    assert s.cache_maxsize > 0
    assert s.rate_limit_min_interval_seconds > 0


def test_settings_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USER_AGENT", "test-agent/1.0")
    monkeypatch.setenv("CACHE_MAXSIZE", "512")
    s = Settings(_env_file=None)
    assert s.user_agent == "test-agent/1.0"
    assert s.cache_maxsize == 512
