"""Tests for comparison.py — multi-site ranking arithmetic (primary gate).

Ranking is server-side and exact-match tested. Tie-break chain:
1. score (desc)
2. poi_density_raw (desc)
3. category_diversity_score (desc)
4. name (asc, None last)
"""

from __future__ import annotations

import pytest

from open_reach_mcp.comparison import SiteScore, compare_sites, rank_sites
from open_reach_mcp.models import CompareSitesResult, RankedSite
from open_reach_mcp.scoring import ScoreBreakdown


def _bd(score: float, poi_raw: float = 0.0, diversity: float = 0.0) -> ScoreBreakdown:
    return ScoreBreakdown(
        score=score,
        breakdown={
            "poi_density_raw": poi_raw,
            "category_diversity_score": diversity,
        },
    )


def _site(
    name: str,
    score: float,
    poi_raw: float = 0.0,
    diversity: float = 0.0,
    lat: float = 3.1,
    lon: float = 101.7,
) -> SiteScore:
    return SiteScore(name=name, lat=lat, lon=lon, score_breakdown=_bd(score, poi_raw, diversity))


# --- rank_sites ------------------------------------------------------------


def test_rank_three_distinct_scores() -> None:
    sites = [_site("A", 0.4), _site("B", 0.9), _site("C", 0.65)]
    ranked = rank_sites(sites)
    assert [r.name for r in ranked] == ["B", "C", "A"]
    assert [r.rank for r in ranked] == [1, 2, 3]


def test_rank_tiebreak_by_poi_density() -> None:
    # Same score; A has higher POI density => ranks first.
    sites = [_site("A", 0.5, poi_raw=50.0), _site("B", 0.5, poi_raw=30.0)]
    ranked = rank_sites(sites)
    assert [r.name for r in ranked] == ["A", "B"]


def test_rank_tiebreak_by_diversity() -> None:
    # Same score and POI density; A has higher diversity => first.
    sites = [
        _site("A", 0.5, poi_raw=40.0, diversity=0.8),
        _site("B", 0.5, poi_raw=40.0, diversity=0.3),
    ]
    ranked = rank_sites(sites)
    assert [r.name for r in ranked] == ["A", "B"]


def test_rank_tiebreak_by_name() -> None:
    # Fully tied on all numeric keys => lexicographic name ascending.
    sites = [
        _site("Beta", 0.5, poi_raw=40.0, diversity=0.5),
        _site("Alpha", 0.5, poi_raw=40.0, diversity=0.5),
    ]
    ranked = rank_sites(sites)
    assert [r.name for r in ranked] == ["Alpha", "Beta"]


def test_rank_none_name_sorts_last() -> None:
    sites = [
        _site("Z", 0.5, poi_raw=40.0, diversity=0.5),
        _site("A", 0.5, poi_raw=40.0, diversity=0.5),
    ]
    # Replace the second site's name with None to confirm None sorts after named.
    sites[1] = SiteScore(name=None, lat=3.1, lon=101.7, score_breakdown=_bd(0.5, 40.0, 0.5))
    ranked = rank_sites(sites)
    assert [r.name for r in ranked] == ["Z", None]


def test_rank_single_site() -> None:
    ranked = rank_sites([_site("Solo", 0.7)])
    assert len(ranked) == 1
    assert ranked[0].rank == 1
    assert ranked[0].score == pytest.approx(0.7)


def test_rank_empty_raises() -> None:
    with pytest.raises(ValueError):
        rank_sites([])


def test_rank_preserves_score_and_coords() -> None:
    ranked = rank_sites([_site("A", 0.9, lat=3.15, lon=101.71)])
    assert ranked[0].lat == pytest.approx(3.15)
    assert ranked[0].lon == pytest.approx(101.71)
    assert ranked[0].score == pytest.approx(0.9)


# --- compare_sites ---------------------------------------------------------


def test_compare_sites_returns_result() -> None:
    sites = [_site("A", 0.4), _site("B", 0.9)]
    result = compare_sites(sites, mode="walk", minutes=10)
    assert isinstance(result, CompareSitesResult)
    assert result.mode == "walk"
    assert result.minutes == 10
    assert len(result.sites) == 2
    assert all(isinstance(s, RankedSite) for s in result.sites)


def test_compare_sites_demo_scenario_order() -> None:
    # Mirrors the brainstorm demo: Bukit Bintang > KLCC > Mont Kiara.
    sites = [
        _site("Mont Kiara", 0.44),
        _site("Bukit Bintang", 0.82),
        _site("KLCC", 0.71),
    ]
    result = compare_sites(sites, mode="walk", minutes=10)
    assert [s.name for s in result.sites] == ["Bukit Bintang", "KLCC", "Mont Kiara"]
    assert [s.rank for s in result.sites] == [1, 2, 3]


def test_compare_sites_empty_raises() -> None:
    with pytest.raises(ValueError):
        compare_sites([], mode="walk", minutes=10)
