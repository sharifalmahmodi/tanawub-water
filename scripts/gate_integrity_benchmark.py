"""Equity-gate integrity benchmark (0.8.0).

PRE-REGISTERED 2026-12-30, before the fix was implemented (legacy
numbers first measured live on unmodified 0.7.0; the legacy gate
logic is reproduced verbatim in this script so the before/after
stays reproducible after the fix).  Do not edit the pass bar after
seeing results; print losses.

Gap under test: the 0.6.0 CI equity gate validates its *thresholds*
(NaN/inf/bool/negative thresholds refuse by name), but not the
*metrics* it compares.  ``Metrics`` was a plain dataclass with no
validation, and NaN comparisons are all False, so a corrupted
candidate silently disarmed the gate.  Measured live on unmodified
0.7.0 against baseline worst10 185.52 / unmet 86.26: candidate
worst10 NaN -> gate PASS, worst10 +inf -> PASS, unmet NaN -> PASS,
unmet -5 -> PASS, mean -1 -> PASS, empty_h 999 -> PASS, worst10
True -> silently read as 1.0, worst10 "185" -> uncaught TypeError.
This is reachable without hand-crafting metrics: finite-but-huge
scenario inputs overflow inside the twin (need 1e308
L/capita/day, every input individually finite and contract-valid)
and 0.7.0 simulate() returned unmet = NaN, objective() = NaN, and
the gate passed that metrics object against itself.  Separately, a
zero baseline made percentage changes +inf, so the gate verdict
serialised to JSON containing the non-standard token ``Infinity``
(rejected by strict JSON parsers) exactly in the
``--format json`` mode CI consumers parse.

Fix under test: ``Metrics`` validates itself at construction
(finite, non-negative, empty hours <= 168/week, bool/string
refused by name via InputContractError), ``compare_metrics``
re-validates both metrics objects (a mutated/bypass-constructed
object cannot disarm it), twin overflow therefore refuses by name
instead of returning NaN metrics, and a percentage change from a
zero baseline is reported as null (undefined) with the violation
logic preserved -- unmet rising from zero still fails the gate,
worst-decile rising from zero still passes that check -- so the
verdict is always strict-JSON serialisable.

Protocol (fixed here, before measuring the fix):
- Corrupted-candidate grid (12 cases) vs the published strong
  baseline metrics; legacy arm = reproduced 0.7.0 gate logic on
  unvalidated metric values, fixed arm = live Metrics construction
  and live compare_metrics on bypass-mutated objects.
- Overflow arm: bundled hetero1500 with need replaced by 1e308
  (finite), 1-week twin, strong equal4 schedule; legacy outcome
  recorded from the live 0.7.0 measurement above, fixed arm =
  live simulate() must refuse by name.
- Zero-baseline arm: baseline all-zero (empty_h 168) vs candidate
  mean 100 / worst10 50 / unmet 10 / empty_h 10.
- Controls: valid gate verdicts (better passes, worse fails with
  2 violations, exact percentage changes), bundled hetero1500
  strong baseline rounded metrics {356.65, 185.52, 86.26, 33.29},
  valid Metrics objective unchanged.

Pass bar (pre-registered):
1. Gap materialises iff legacy gate passes >= 6 corrupted
   candidates, crashes inconsistently on >= 1, the zero-baseline
   legacy verdict is not strict-JSON serialisable, and the legacy
   overflow measurement returned NaN unmet with a passing gate.
2. Fix passes iff every corrupted case refuses by name both at
   Metrics construction and at compare_metrics on a
   bypass-mutated object, overflow simulate() raises
   InputContractError, zero-baseline percentage changes are null
   with strict-JSON serialisation succeeding and the unmet
   violation still failing the gate, and all controls hold.

Declared residual: validation bounds metrics to physically
possible values; it does not judge whether a finite, non-negative
metrics object was honestly measured -- that remains the twin's
and operator's responsibility.  Headline metrics are not re-run
for this slice; the bundled control is re-simulated only as a
byte-identical check.

Usage: python scripts/gate_integrity_benchmark.py
       [--out docs/gate-integrity.json]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tanawub.domain import InputContractError, Metrics  # noqa: E402
from tanawub.gate import compare_metrics  # noqa: E402
from tanawub.hydraulics import bundled_scenario, load_bundled  # noqa: E402
from tanawub.tanawub import baseline_equal4  # noqa: E402
from tanawub.twin import Twin  # noqa: E402

BASE = (356.65, 185.52, 86.26, 33.29)  # published strong baseline
FIELDS = ("mean_litres_per_capita_week",
          "worst_decile_litres_per_capita_week",
          "unmet_litres_per_capita_week",
          "empty_hours_per_household_week")
# (label, field index, corrupted value)
GRID = [
    ("worst10 NaN", 1, float("nan")),
    ("worst10 +inf", 1, float("inf")),
    ("worst10 -inf", 1, float("-inf")),
    ("unmet NaN", 2, float("nan")),
    ("mean +inf", 0, float("inf")),
    ("mean -1", 0, -1.0),
    ("worst10 -50", 1, -50.0),
    ("unmet -5", 2, -5.0),
    ("empty_h -1", 3, -1.0),
    ("empty_h 999", 3, 999.0),
    ("worst10 True", 1, True),
    ("worst10 string", 1, "185"),
]
LEGACY_OVERFLOW = {
    "measured_on": "unmodified 0.7.0, live, 2026-12-30",
    "need_litres_per_capita_day": 1e308,
    "unmet": "NaN",
    "objective": "NaN",
    "gate_vs_itself_passed": True,
}


def legacy_pct(new, old):
    """0.7.0 gate._pct, verbatim."""
    if old == 0:
        return 0.0 if new == 0 else math.inf
    return (new - old) / old * 100.0


def legacy_compare(baseline, candidate,
                   max_worst_drop_pct=2.0,
                   max_unmet_increase_pct=2.0):
    """0.7.0 compare_metrics verdict logic on raw tuples
    (mean, worst10, unmet, empty_h), verbatim comparisons."""
    worst_change = legacy_pct(candidate[1], baseline[1])
    unmet_change = legacy_pct(candidate[2], baseline[2])
    violations = []
    if worst_change < -max_worst_drop_pct:
        violations.append("worst decile drop")
    if unmet_change > max_unmet_increase_pct:
        violations.append("unmet increase")
    return {
        "passed": not violations,
        "violations": violations,
        "worst_decile_change_pct": round(worst_change, 3),
        "unmet_change_pct": round(unmet_change, 3),
        "mean_change_pct": round(
            legacy_pct(candidate[0], baseline[0]), 3),
    }


def strict_json_ok(obj) -> bool:
    try:
        json.dumps(obj, allow_nan=False)
    except (ValueError, TypeError):
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    root = os.path.join(os.path.dirname(__file__), "..")
    out_path = args.out or os.path.join(
        root, "docs", "gate-integrity.json")

    rows = []
    legacy_passed = legacy_crashed = 0
    fixed_refused = 0
    for label, index, value in GRID:
        candidate = list(BASE)
        candidate[index] = value
        try:
            legacy = legacy_compare(BASE, tuple(candidate))
            legacy_outcome = ("PASS (disarmed)" if legacy["passed"]
                              else "fail")
            legacy_passed += bool(legacy["passed"])
        except Exception as exc:  # noqa: BLE001 - measured outcome
            legacy_outcome = f"crash {type(exc).__name__}"
            legacy_crashed += 1
        try:
            Metrics(*candidate)
            construction = "accepted"
        except InputContractError as exc:
            construction = f"refused: {exc}"
        except Exception as exc:  # noqa: BLE001 - measured outcome
            construction = f"crash {type(exc).__name__}: {exc}"
        bypassed = Metrics(*BASE)
        object.__setattr__(bypassed, FIELDS[index], value)
        try:
            compare_metrics(Metrics(*BASE), bypassed)
            gate_outcome = "accepted"
        except InputContractError as exc:
            gate_outcome = f"refused: {exc}"
        except Exception as exc:  # noqa: BLE001 - measured outcome
            gate_outcome = f"crash {type(exc).__name__}: {exc}"
        refused = construction.startswith("refused") and \
            gate_outcome.startswith("refused")
        fixed_refused += bool(refused)
        rows.append({
            "case": label,
            "legacy_gate": legacy_outcome,
            "fixed_construction": construction,
            "fixed_gate_on_bypassed_object": gate_outcome,
        })

    cache, diurnal, raw = load_bundled()
    scenario = bundled_scenario("hetero1500", raw)
    overflow_scenario = dataclasses.replace(
        scenario, need_litres_per_capita_day=1e308)
    overflow_twin = Twin(overflow_scenario, cache, diurnal, weeks=1)
    try:
        overflow_metrics = overflow_twin.simulate(
            baseline_equal4(), "deficit_first")
        overflow_fixed = {
            "outcome": "accepted",
            "unmet": overflow_metrics.unmet_litres_per_capita_week,
        }
    except InputContractError as exc:
        overflow_fixed = {"outcome": f"refused: {exc}"}

    zero_baseline = (0.0, 0.0, 0.0, 168.0)
    zero_candidate = (100.0, 50.0, 10.0, 10.0)
    legacy_zero = legacy_compare(zero_baseline, zero_candidate)
    fixed_zero = compare_metrics(Metrics(*zero_baseline),
                                 Metrics(*zero_candidate))
    zero_arm = {
        "legacy": {**legacy_zero,
                   "strict_json": strict_json_ok(legacy_zero)},
        "fixed": {
            "passed": fixed_zero["passed"],
            "violations": fixed_zero["violations"],
            "worst_decile_change_pct":
                fixed_zero["worst_decile_change_pct"],
            "unmet_change_pct": fixed_zero["unmet_change_pct"],
            "mean_change_pct": fixed_zero["mean_change_pct"],
            "strict_json": strict_json_ok(fixed_zero),
        },
    }

    twin = Twin(scenario, cache, diurnal)
    strong = twin.simulate(baseline_equal4(), "deficit_first")
    better = compare_metrics(
        Metrics(*BASE), Metrics(354.26, 232.74, 79.41, 30.98))
    worse = compare_metrics(
        Metrics(*BASE), Metrics(340.16, 175.16, 94.88, 36.42))
    controls = {
        "bundled_strong_rounded_metrics": strong.to_dict(),
        "published_strong_rounded_metrics": {
            "mean": 356.65, "worst10": 185.52,
            "unmet": 86.26, "empty_h": 33.29},
        "valid_better_passes": better["passed"],
        "valid_worse_violations": len(worse["violations"]),
        "valid_worse_worst_change_pct":
            worse["worst_decile_change_pct"],
        "valid_objective": round(Metrics(*BASE).objective(), 2),
    }
    controls_ok = bool(
        controls["bundled_strong_rounded_metrics"]
        == controls["published_strong_rounded_metrics"]
        and better["passed"] is True
        and len(worse["violations"]) == 2
        and controls["valid_objective"] == 142.39)

    gap = bool(legacy_passed >= 6 and legacy_crashed >= 1
               and not zero_arm["legacy"]["strict_json"]
               and LEGACY_OVERFLOW["unmet"] == "NaN"
               and LEGACY_OVERFLOW["gate_vs_itself_passed"])
    fixed_ok = bool(
        fixed_refused == len(GRID)
        and overflow_fixed["outcome"].startswith("refused")
        and zero_arm["fixed"]["worst_decile_change_pct"] is None
        and zero_arm["fixed"]["unmet_change_pct"] is None
        and zero_arm["fixed"]["strict_json"]
        and zero_arm["fixed"]["passed"] is False
        and controls_ok)

    result = {
        "benchmark": "equity-gate integrity (0.8.0)",
        "pre_registered": "2026-12-30, before the fix; see "
                          "scripts/gate_integrity_benchmark.py "
                          "docstring",
        "corrupted_candidate_grid": rows,
        "legacy_passed_count": legacy_passed,
        "legacy_crashed_count": legacy_crashed,
        "grid_size": len(GRID),
        "fixed_refused_count": fixed_refused,
        "overflow": {"legacy": LEGACY_OVERFLOW,
                     "fixed": overflow_fixed},
        "zero_baseline": zero_arm,
        "controls": controls,
        "verdict": {
            "gap_materialises": gap,
            "fix_passes": fixed_ok,
            "pass_bar": "gap: legacy passes >= 6 corrupted "
                        "candidates, crashes >= 1, zero-baseline "
                        "verdict not strict-JSON, legacy overflow "
                        "NaN unmet with passing gate; fix: all "
                        "grid cases refuse by name at construction "
                        "and at the gate, overflow simulate "
                        "refuses, zero-baseline pcts null + strict "
                        "JSON + unmet violation preserved, controls "
                        "hold (pre-registered 2026-12-30)",
        },
        "declared_residual": "validation bounds metrics to "
                             "physically possible values; it does "
                             "not judge whether finite metrics were "
                             "honestly measured. Headline metrics "
                             "not re-run; bundled control "
                             "re-simulated only as a byte-identical "
                             "check.",
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
