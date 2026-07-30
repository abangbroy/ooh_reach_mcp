"""Tests for scoring.py — the PRIMARY correctness gate.

All arithmetic is exact-match against hand-computed values. No network, no
upstream objects: inputs are plain dataclasses. This is the differentiator and
must be polished to >=80% coverage.
"""

from __future__ import annotations

import math

import pytest

from open_reach_mcp.models import ScoreWeights
from open_reach_mcp.scoring import (
    CatchmentInputs,
    POISample,
    ScoreBreakdown,
    category_counts,
    category_diversity,
    gravity_weight,
    gravity_weighted_density,
    junction_density,
    normalize_weights,
    poi_density,
    site_reach_score,
)

# --- low-level helpers -----------------------------------------------------


def test_category_counts() -> None:
    pois = [POISample("cafe"), POISample("cafe"), POISample("retail")]
    assert category_counts(pois) == {"cafe": 2, "retail": 1}


def test_category_counts_empty() -> None:
    assert category_counts([]) == {}


def test_poi_density() -> None:
    # 50 POIs over 1 km^2 == 50 per km^2.
    assert poi_density(50, 1_000_000) == pytest.approx(50.0)


def test_poi_density_zero_area() -> None:
    assert poi_density(5, 0.0) == 0.0


def test_junction_density() -> None:
    assert junction_density(60, 1_000_000) == pytest.approx(60.0)


def test_junction_density_zero_area() -> None:
    assert junction_density(10, 0.0) == 0.0


def test_gravity_weight_at_zero_distance() -> None:
    assert gravity_weight(POISample("cafe", distance_m=0.0)) == pytest.approx(1.0)


def test_gravity_weight_decay() -> None:
    # exp(-300/300) == exp(-1)
    assert gravity_weight(POISample("cafe", distance_m=300.0)) == pytest.approx(math.exp(-1))


def test_gravity_weight_none_distance_is_unit() -> None:
    assert gravity_weight(POISample("cafe", distance_m=None)) == pytest.approx(1.0)


def test_gravity_weight_negative_distance_is_zero() -> None:
    assert gravity_weight(POISample("cafe", distance_m=-5.0)) == 0.0


def test_gravity_weighted_density_zero_area() -> None:
    assert gravity_weighted_density([POISample("cafe", 0.0)], 0.0) == 0.0


def test_normalize_zero_reference_is_zero() -> None:
    from open_reach_mcp.scoring import _normalize

    assert _normalize(5.0, 0.0) == 0.0


def test_gravity_weighted_density_two_pois() -> None:
    pois = [POISample("cafe", 0.0), POISample("cafe", 300.0)]
    expected = (1.0 + math.exp(-1)) / 1.0  # area = 1 km^2
    assert gravity_weighted_density(pois, 1_000_000) == pytest.approx(expected)


def test_category_diversity_single_category_is_zero() -> None:
    assert category_diversity({"cafe": 10}) == pytest.approx(0.0)


def test_category_diversity_uniform_is_one() -> None:
    assert category_diversity({"cafe": 5, "retail": 5}) == pytest.approx(1.0)


def test_category_diversity_mixed() -> None:
    # {cafe:2, restaurant:1, transit:1} => normalized Shannon entropy.
    counts = {"cafe": 2, "restaurant": 1, "transit": 1}
    expected = 1.0397207708399179 / math.log(3)
    assert category_diversity(counts) == pytest.approx(expected)


def test_category_diversity_empty() -> None:
    assert category_diversity({}) == 0.0


# --- weight normalization --------------------------------------------------


def test_normalize_weights_defaults_unchanged() -> None:
    w = normalize_weights(ScoreWeights())
    assert w == pytest.approx((0.6, 0.2, 0.2))


def test_normalize_weights_sums_to_one() -> None:
    w = normalize_weights(
        ScoreWeights(poi_density=2.0, junction_density=1.0, category_diversity=1.0)
    )
    assert w == pytest.approx((0.5, 0.25, 0.25))
    assert sum(w) == pytest.approx(1.0)


def test_normalize_weights_all_zero_falls_back_uniform() -> None:
    w = normalize_weights(
        ScoreWeights(poi_density=0.0, junction_density=0.0, category_diversity=0.0)
    )
    assert w == pytest.approx((1 / 3, 1 / 3, 1 / 3))


# --- composite site_reach_score (exact-match scenarios) -------------------


def test_site_reach_score_empty_is_zero() -> None:
    inputs = CatchmentInputs(pois=[], junction_count=0, area_m2=1_000_000, minutes=10)
    result = site_reach_score(inputs)
    assert result.score == pytest.approx(0.0)
    assert result.breakdown["raw"]["poi_total"] == 0


def test_site_reach_score_dense_single_category() -> None:
    # 50 cafes all at the site (w=1.0), 1 km^2, 60 junctions => both densities
    # hit reference max; single category => diversity 0.
    pois = [POISample("cafe", 0.0) for _ in range(50)]
    inputs = CatchmentInputs(pois=pois, junction_count=60, area_m2=1_000_000, minutes=10)
    result = site_reach_score(inputs)
    # 0.6*1.0 + 0.2*1.0 + 0.2*0.0
    assert result.score == pytest.approx(0.8)
    assert result.breakdown["poi_density_score"] == pytest.approx(1.0)
    assert result.breakdown["junction_density_score"] == pytest.approx(1.0)
    assert result.breakdown["category_diversity_score"] == pytest.approx(0.0)
    assert 0.0 <= result.score <= 1.0


def test_site_reach_score_gravity_decay() -> None:
    pois = [POISample("cafe", 0.0), POISample("cafe", 300.0)]
    inputs = CatchmentInputs(pois=pois, junction_count=0, area_m2=1_000_000, minutes=10)
    result = site_reach_score(inputs)
    poi_raw = (1.0 + math.exp(-1)) / 1.0
    expected_score = 0.6 * (poi_raw / 50.0)
    assert result.score == pytest.approx(expected_score)
    assert result.breakdown["poi_density_raw"] == pytest.approx(poi_raw)


def test_site_reach_score_custom_weights_change_result() -> None:
    pois = [POISample("cafe", 0.0) for _ in range(50)]
    inputs = CatchmentInputs(pois=pois, junction_count=60, area_m2=1_000_000, minutes=10)
    # Bias entirely to junction density => score == junction sub-score == 1.0
    result = site_reach_score(
        inputs, ScoreWeights(poi_density=0.0, junction_density=1.0, category_diversity=0.0)
    )
    assert result.score == pytest.approx(1.0)


def test_site_reach_score_clamps_above_reference() -> None:
    # 500 POIs at site over 1 km^2 >> reference 50 => poi sub-score clamps to 1.0.
    pois = [POISample("cafe", 0.0) for _ in range(500)]
    inputs = CatchmentInputs(pois=pois, junction_count=0, area_m2=1_000_000, minutes=10)
    result = site_reach_score(inputs)
    assert result.breakdown["poi_density_score"] == pytest.approx(1.0)


def test_site_reach_score_returns_breakdown_dict() -> None:
    inputs = CatchmentInputs(
        pois=[POISample("cafe")], junction_count=1, area_m2=1_000_000, minutes=5
    )
    result = site_reach_score(inputs)
    assert isinstance(result, ScoreBreakdown)
    for key in (
        "poi_density_raw",
        "poi_density_score",
        "junction_density_raw",
        "junction_density_score",
        "category_diversity_score",
        "weights",
        "raw",
    ):
        assert key in result.breakdown
    assert result.breakdown["raw"]["category_counts"] == {"cafe": 1}
    assert result.breakdown["raw"]["minutes"] == 5
