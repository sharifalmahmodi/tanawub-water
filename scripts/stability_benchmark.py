"""Schedule-churn / stability-aware re-optimisation benchmark (0.7.0).

PRE-REGISTERED 2026-12-29, before any arm was run on this sequence.
Do not edit the pass bar after seeing results; print losses.

Gap under test: Tanawub's predictability claim is a fixed weekly
rotation households can plan around, yet the only re-optimisation
path before 0.7.0 was from scratch (``optimise`` /
``optimise_guarded``).  When need drifts week to week, re-optimising
from scratch may flip announced zone days/hours wholesale --
destroying the predictability the rotation exists to provide --
while holding the announced rotation fixed forfeits equity as
inputs drift (the abundance-regime loss in docs/robustness.json is
the fixed-schedule side of this).  No code before 0.7.0 measured or
priced schedule churn.

Protocol (fixed here, before measuring):
- Scenario hetero1500 (Net3 benchmark, modelled households), cap 1,
  deficit-first filling, 4 blocks/zone (8 zone-hours), 6-week twin,
  objective worst10 - 0.5*unmet -- the headline regime.
- Announced rotation at week 1 = the published cap-1 schedule from
  docs/evaluation.json (need 65).  Need then drifts over four
  transition weeks: 72, 80, 58, 50 L/capita/day (seasonal rise into
  scarcity, then fall into the abundance regime).  This is a stress
  sequence, not a claim about typical weekly need movement.
- Three arms, each scored on the twin at that week's need:
  fixed   -- announced rotation held unchanged (churn 0);
  scratch -- optimise() from scratch each week; churn counted
             against that arm's previous announced schedule;
  stable  -- optimise_stable() from that arm's previous announced
             schedule at the shipped default churn penalty
             (3.0 objective units per moved block, chosen a priori
             in tanawub.py, not tuned on this sequence).
  The 0.2.0 abundance guard is not applied to any arm: it compares
  against a fixed baseline schedule and would confound churn.
- Aggregates over the four transition weeks: mean objective /
  worst10 / unmet, total and mean changed blocks per transition
  (block = one announced 2 h (zone, start); see schedule_churn).

Pass bar (pre-registered):
1. Gap materialises iff scratch changes on average >= 4.0 of the 16
   announced blocks per transition AND scratch mean objective beats
   fixed mean objective (i.e. churn is real and holding fixed does
   lose something).
2. Stability arm passes iff its total changed blocks <= 50% of
   scratch's total AND its mean objective retains >= 50% of
   scratch's mean-objective gain over fixed AND beats fixed.

Whatever the outcome, all arms and losses are written to
docs/stability.json.  Simulation on a benchmark network with
modelled households -- no utility pilot claimed, and churn here is
announced-block churn, not measured household behaviour.

Usage: python scripts/stability_benchmark.py [--out docs/stability.json]
Writes partial results after each week (complete=false) so an
interrupted run still leaves its measurements on disk.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tanawub.domain import OptimiseConfig, Schedule  # noqa: E402
from tanawub.hydraulics import bundled_scenario, load_bundled  # noqa: E402
from tanawub.tanawub import (DEFAULT_CHURN_PENALTY, optimise,  # noqa: E402
                             optimise_stable, schedule_churn)
from tanawub.twin import Twin  # noqa: E402

NEEDS = [65, 72, 80, 58, 50]
RULE = "deficit_first"


def published_schedule(root: str) -> Schedule:
    with open(os.path.join(root, "docs", "evaluation.json"),
              encoding="utf-8") as fh:
        evaluation = json.load(fh)
    return Schedule.from_dict(
        evaluation["scenarios"]["hetero1500"]["opt_cap1_deficit"]
        ["schedule"])


def arm_row(schedule, metrics, previous, evaluations, runtime):
    churn = schedule_churn(previous, schedule)
    return {
        "schedule": schedule.to_dict(),
        "metrics": metrics.to_dict(),
        "objective": round(metrics.objective(), 2),
        "changed_blocks": churn["changed_blocks"],
        "total_blocks": churn["total_blocks"],
        "evaluations": evaluations,
        "runtime_seconds": round(runtime, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    root = os.path.join(os.path.dirname(__file__), "..")
    out_path = args.out or os.path.join(root, "docs", "stability.json")

    cache, diurnal, raw = load_bundled()
    base = bundled_scenario("hetero1500", raw)
    announced = published_schedule(root)
    config = OptimiseConfig(cap=1, rule=RULE, blocks_per_zone=4)

    result = {
        "benchmark": "schedule churn under drifting need (0.7.0)",
        "pre_registered": "2026-12-29, before any arm ran; see "
                          "scripts/stability_benchmark.py docstring",
        "scenario": "hetero1500 (EPANET Net3 benchmark, modelled "
                    "households; no utility pilot)",
        "regime": "cap 1, deficit-first, 4 blocks/zone, 6-week twin, "
                  "objective worst10 - 0.5*unmet",
        "needs_litres_per_capita_day": NEEDS,
        "churn_penalty": DEFAULT_CHURN_PENALTY,
        "announced_week1_schedule": announced.to_dict(),
        "weeks": [],
        "complete": False,
    }

    def flush():
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)

    previous = {"fixed": announced, "scratch": announced,
                "stable": announced}
    for index, need in enumerate(NEEDS):
        scenario = dataclasses.replace(
            base, need_litres_per_capita_day=float(need))
        twin = Twin(scenario, cache, diurnal, weeks=6)
        week = {"week": index + 1, "need": need, "arms": {}}
        if index == 0:
            metrics = twin.simulate(announced, RULE)
            for arm in previous:
                week["arms"][arm] = arm_row(
                    announced, metrics, announced, 0, 0.0)
        else:
            started = time.perf_counter()
            metrics = twin.simulate(announced, RULE)
            week["arms"]["fixed"] = arm_row(
                announced, metrics, previous["fixed"], 0,
                time.perf_counter() - started)

            started = time.perf_counter()
            scratch = optimise(twin, config)
            week["arms"]["scratch"] = arm_row(
                scratch.schedule, scratch.metrics, previous["scratch"],
                scratch.evaluations, time.perf_counter() - started)
            previous["scratch"] = scratch.schedule

            started = time.perf_counter()
            stable = optimise_stable(
                twin, previous["stable"],
                churn_penalty=DEFAULT_CHURN_PENALTY, config=config)
            week["arms"]["stable"] = arm_row(
                stable.schedule, stable.metrics, previous["stable"],
                stable.evaluations, time.perf_counter() - started)
            previous["stable"] = stable.schedule
        result["weeks"].append(week)
        flush()
        print(f"week {index + 1} need {need}: " + "; ".join(
            f"{arm} obj {row['objective']} worst10 "
            f"{row['metrics']['worst10']} unmet "
            f"{row['metrics']['unmet']} changed "
            f"{row['changed_blocks']}"
            for arm, row in week["arms"].items()), flush=True)

    transitions = result["weeks"][1:]
    aggregates = {}
    for arm in ("fixed", "scratch", "stable"):
        rows = [w["arms"][arm] for w in transitions]
        aggregates[arm] = {
            "mean_objective": round(
                sum(r["objective"] for r in rows) / len(rows), 2),
            "mean_worst10": round(
                sum(r["metrics"]["worst10"] for r in rows)
                / len(rows), 2),
            "mean_unmet": round(
                sum(r["metrics"]["unmet"] for r in rows) / len(rows), 2),
            "total_changed_blocks": sum(
                r["changed_blocks"] for r in rows),
            "mean_changed_blocks_per_transition": round(
                sum(r["changed_blocks"] for r in rows) / len(rows), 2),
        }
    fixed, scratch, stable = (aggregates[a] for a in
                              ("fixed", "scratch", "stable"))
    gain = scratch["mean_objective"] - fixed["mean_objective"]
    retained = (stable["mean_objective"] - fixed["mean_objective"]) \
        / gain if gain > 0 else None
    result["aggregates_transition_weeks"] = aggregates
    result["verdict"] = {
        "gap_materialises": bool(
            scratch["mean_changed_blocks_per_transition"] >= 4.0
            and gain > 0),
        "stable_passes": bool(
            stable["total_changed_blocks"]
            <= 0.5 * scratch["total_changed_blocks"]
            and retained is not None and retained >= 0.5
            and stable["mean_objective"] > fixed["mean_objective"]),
        "scratch_gain_over_fixed_mean_objective": round(gain, 2),
        "stable_retained_fraction_of_scratch_gain": (
            round(retained, 4) if retained is not None else None),
        "pass_bar": "gap: scratch mean changed >= 4.0/16 blocks per "
                    "transition and scratch mean objective > fixed; "
                    "stable: total changed <= 50% of scratch, "
                    "retains >= 50% of scratch gain over fixed, "
                    "beats fixed (pre-registered 2026-12-29)",
    }
    result["complete"] = True
    flush()
    print(json.dumps({"aggregates": aggregates,
                      "verdict": result["verdict"]}, indent=2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
