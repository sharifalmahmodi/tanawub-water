"""Equity, predictability and tanker-avoidance analytics.

The tanker figure is a *proxy*: unmet litres converted at an assumed
tanker size and price.  It is not measured tanker purchases, and is
labelled as a proxy everywhere it appears.
"""
from __future__ import annotations

import math

from .domain import HOURS_PER_WEEK, Schedule


def weighted_gini(values: list[float], weights: list[float]) -> float:
    """Population-weighted Gini coefficient of per-capita delivery."""
    pairs = sorted(zip(values, weights))
    total_w = sum(weights)
    total_v = sum(v * w for v, w in pairs)
    if total_w <= 0 or total_v <= 0:
        return 0.0
    cum_w = cum_v = area = 0.0
    for v, w in pairs:
        cum_w += w
        cum_v += v * w
        area += w * (2 * cum_v - v * w)
    return max(0.0, 1.0 - area / (total_w * total_v))


def decile_profile(values: list[float], weights: list[float]) -> list[float]:
    """Mean delivery in each population decile, worst first."""
    pairs = sorted(zip(values, weights))
    total_w = sum(weights)
    deciles: list[float] = []
    acc_v = acc_w = 0.0
    target = total_w / 10.0
    for v, w in pairs:
        acc_v += v * w
        acc_w += w
        if acc_w >= target and len(deciles) < 9:
            deciles.append(acc_v / acc_w)
            acc_v = acc_w = 0.0
    if acc_w:
        deciles.append(acc_v / acc_w)
    return [round(d, 1) for d in deciles]


def predictability(schedule: Schedule) -> dict:
    """Rotation regularity households can plan around.

    The rotation is fixed weekly by construction (announced windows
    repeat), so this reports the within-week structure: sessions per
    zone, longest dry gap per zone, and gap regularity (coefficient
    of variation of inter-session gaps; lower = more even spacing).
    """
    zones = {}
    for z, starts in sorted(schedule.blocks.items()):
        if not starts:
            zones[str(z)] = {"sessions_per_week": 0,
                             "longest_dry_gap_h": HOURS_PER_WEEK,
                             "gap_cv": None}
            continue
        ordered = sorted(starts)
        gaps = []
        for i, s in enumerate(ordered):
            nxt = ordered[(i + 1) % len(ordered)]
            gap = (nxt - (s + 2)) % HOURS_PER_WEEK
            gaps.append(gap)
        mean_gap = sum(gaps) / len(gaps)
        var = sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)
        zones[str(z)] = {
            "sessions_per_week": len(ordered),
            "longest_dry_gap_h": max(gaps),
            "gap_cv": round(math.sqrt(var) / mean_gap, 3)
            if mean_gap else None,
        }
    return {"fixed_weekly_rotation": True, "zones": zones}


def tanker_proxy(unmet_litres_per_capita_week: float, population: float,
                 tanker_litres: float = 5000.0,
                 price_per_tanker: float | None = None) -> dict:
    """PROXY: unmet volume expressed as tanker loads.

    Assumes every unmet litre would otherwise be bought from a
    tanker of ``tanker_litres``; households in reality also ration,
    borrow, and go without, so treat this as an upper-bound volume
    proxy, never as measured purchases or savings.
    """
    unmet_m3_week = unmet_litres_per_capita_week * population / 1000.0
    loads = unmet_m3_week * 1000.0 / tanker_litres
    out = {
        "proxy": True,
        "assumed_tanker_litres": tanker_litres,
        "unmet_m3_per_week": round(unmet_m3_week, 1),
        "tanker_loads_equivalent_per_week": round(loads, 1),
    }
    if price_per_tanker is not None:
        out["assumed_price_per_tanker"] = price_per_tanker
        out["proxy_cost_per_week"] = round(loads * price_per_tanker, 2)
    return out


def equity_summary(detail_lpc: list[float], pop: list[float]) -> dict:
    return {
        "gini": round(weighted_gini(detail_lpc, pop), 4),
        "decile_means_litres_per_capita_week": decile_profile(
            detail_lpc, pop),
    }
