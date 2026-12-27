"""CI equity gate (0.6.0): compare a candidate rotation schedule with a
baseline schedule on the same twin, and fail when the worst-served
households regress -- even if mean delivery improves.

This is a policy gate over twin simulation, not a field measurement:
thresholds are the operator's choice, and passing says nothing about a
real network. It exists so a schedule change in a pull request cannot
silently starve the worst decile.
"""
from __future__ import annotations

import math

from .domain import InputContractError, Metrics


def _pct(new: float, old: float) -> float:
    if old == 0:
        return 0.0 if new == 0 else math.inf
    return (new - old) / old * 100.0


def compare_metrics(baseline: Metrics, candidate: Metrics,
                    max_worst_drop_pct: float = 2.0,
                    max_unmet_increase_pct: float = 2.0,
                    min_worst_decile: float | None = None) -> dict:
    """Return a gate verdict dict; ``passed`` False lists violations."""
    for name, value in [("max_worst_drop_pct", max_worst_drop_pct),
                        ("max_unmet_increase_pct", max_unmet_increase_pct)]:
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or value < 0:
            raise InputContractError(
                f"{name} must be a finite number >= 0, got {value!r}")
    if min_worst_decile is not None and (
            isinstance(min_worst_decile, bool)
            or not isinstance(min_worst_decile, (int, float))
            or not math.isfinite(min_worst_decile) or min_worst_decile < 0):
        raise InputContractError(
            f"min_worst_decile must be a finite number >= 0, "
            f"got {min_worst_decile!r}")
    worst_change = _pct(candidate.worst_decile_litres_per_capita_week,
                        baseline.worst_decile_litres_per_capita_week)
    unmet_change = _pct(candidate.unmet_litres_per_capita_week,
                        baseline.unmet_litres_per_capita_week)
    violations = []
    if worst_change < -max_worst_drop_pct:
        violations.append(
            f"worst decile {baseline.worst_decile_litres_per_capita_week:.2f}"
            f" -> {candidate.worst_decile_litres_per_capita_week:.2f} "
            f"L/capita/week ({worst_change:+.2f}%, allowed drop "
            f"{max_worst_drop_pct}%)")
    if unmet_change > max_unmet_increase_pct:
        violations.append(
            f"unmet need {baseline.unmet_litres_per_capita_week:.2f} -> "
            f"{candidate.unmet_litres_per_capita_week:.2f} L/capita/week "
            f"({unmet_change:+.2f}%, allowed increase "
            f"{max_unmet_increase_pct}%)")
    if min_worst_decile is not None and \
            candidate.worst_decile_litres_per_capita_week < min_worst_decile:
        violations.append(
            f"worst decile {candidate.worst_decile_litres_per_capita_week:.2f}"
            f" below floor {min_worst_decile} L/capita/week")
    return {
        "passed": not violations,
        "violations": violations,
        "baseline": baseline.to_dict(),
        "candidate": candidate.to_dict(),
        "worst_decile_change_pct": round(worst_change, 3),
        "unmet_change_pct": round(unmet_change, 3),
        "mean_change_pct": round(_pct(
            candidate.mean_litres_per_capita_week,
            baseline.mean_litres_per_capita_week), 3),
        "thresholds": {
            "max_worst_drop_pct": max_worst_drop_pct,
            "max_unmet_increase_pct": max_unmet_increase_pct,
            "min_worst_decile": min_worst_decile,
        },
    }
