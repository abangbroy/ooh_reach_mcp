"""compare_sites ranking arithmetic — the multi-site differentiator.

Pure: consumes pre-computed :class:`scoring.ScoreBreakdown` values and produces
a deterministic, server-side ranking. The LLM never does the ranking math.

Tie-break chain (all documented, deterministic):
1. ``score`` descending.
2. ``poi_density_raw`` descending (finer than the clamped sub-score).
3. ``category_diversity_score`` descending.
4. ``name`` ascending, with ``None`` names sorting last.

A final stable-sort guarantee means input order is the ultimate tie-breaker when
every key above is equal.
"""

from __future__ import annotations

from dataclasses import dataclass

from open_reach_mcp.models import CompareSitesResult, RankedSite
from open_reach_mcp.scoring import ScoreBreakdown


@dataclass(frozen=True)
class SiteScore:
    """A site plus its pre-computed score breakdown."""

    name: str | None
    lat: float
    lon: float
    score_breakdown: ScoreBreakdown


def _sort_key(site: SiteScore) -> tuple:
    bd = site.score_breakdown.breakdown
    poi_raw = float(bd.get("poi_density_raw", 0.0) or 0.0)
    diversity = float(bd.get("category_diversity_score", 0.0) or 0.0)
    name = site.name
    # name ascending with None last: (is_none_flag, name-or-empty).
    name_key = (name is None, name if name is not None else "")
    return (-site.score_breakdown.score, -poi_raw, -diversity, name_key)


def rank_sites(site_scores: list[SiteScore]) -> list[RankedSite]:
    """Rank sites by the documented tie-break chain. Ranks are 1-indexed (1 = best)."""
    if not site_scores:
        raise ValueError("Cannot rank an empty list of sites.")

    ordered = sorted(site_scores, key=_sort_key)
    ranked: list[RankedSite] = []
    for rank, site in enumerate(ordered, start=1):
        ranked.append(
            RankedSite(
                name=site.name,
                lat=site.lat,
                lon=site.lon,
                score=site.score_breakdown.score,
                rank=rank,
                breakdown=site.score_breakdown.breakdown,
            )
        )
    return ranked


def compare_sites(site_scores: list[SiteScore], mode: str, minutes: int) -> CompareSitesResult:
    """Build a :class:`CompareSitesResult` from ranked sites."""
    ranked = rank_sites(site_scores)
    return CompareSitesResult(mode=mode, minutes=minutes, sites=ranked)
