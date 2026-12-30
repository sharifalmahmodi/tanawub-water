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


def _pct(new: float, old: float) -> float | None:
    """Percentage change, or None when undefined (non-zero value
    from a zero baseline).  Before 0.8.0 this returned +inf, so a
    zero-baseline verdict serialised to JSON containing the
    non-standard token ``Infinity`` that strict parsers reject --
    in exactly the ``--format json`` mode CI consumes."""
    if old == 0:
        return 0.0 if new == 0 else None
    return (new - old) / old * 100.0


def _rounded_pct(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def compare_metrics(baseline: Metrics, candidate: Metrics,
                    max_worst_drop_pct: float = 2.0,
                    max_unmet_increase_pct: float = 2.0,
                    min_worst_decile: float | None = None) -> dict:
    """Return a gate verdict dict; ``passed`` False lists violations.

    Both metrics objects are re-validated here (0.8.0), not only at
    construction: NaN comparisons are all False, so corrupted
    metrics would otherwise disarm every check below and pass.
    Percentage changes from a zero baseline are None (undefined);
    the verdict is always strict-JSON serialisable.
    """
    for label, metrics in (("baseline", baseline),
                           ("candidate", candidate)):
        if not isinstance(metrics, Metrics):
            raise InputContractError(
                f"{label} metrics must be a Metrics object, got "
                f"{type(metrics).__name__}")
        metrics.validate()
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
    # worst_change None = worst decile rose from a zero baseline:
    # an improvement, never a drop violation.  unmet_change None =
    # unmet need rose from zero: any positive rise from zero
    # exceeds a percentage allowance, so it still fails.
    if worst_change is not None and worst_change < -max_worst_drop_pct:
        violations.append(
            f"worst decile {baseline.worst_decile_litres_per_capita_week:.2f}"
            f" -> {candidate.worst_decile_litres_per_capita_week:.2f} "
            f"L/capita/week ({worst_change:+.2f}%, allowed drop "
            f"{max_worst_drop_pct}%)")
    if unmet_change is None or unmet_change > max_unmet_increase_pct:
        change = ("from a zero baseline, percentage undefined"
                  if unmet_change is None
                  else f"{unmet_change:+.2f}%")
        violations.append(
            f"unmet need {baseline.unmet_litres_per_capita_week:.2f} -> "
            f"{candidate.unmet_litres_per_capita_week:.2f} L/capita/week "
            f"({change}, allowed increase "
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
        "worst_decile_change_pct": _rounded_pct(worst_change),
        "unmet_change_pct": _rounded_pct(unmet_change),
        "mean_change_pct": _rounded_pct(_pct(
            candidate.mean_litres_per_capita_week,
            baseline.mean_litres_per_capita_week)),
        "thresholds": {
            "max_worst_drop_pct": max_worst_drop_pct,
            "max_unmet_increase_pct": max_unmet_increase_pct,
            "min_worst_decile": min_worst_decile,
        },
    }
