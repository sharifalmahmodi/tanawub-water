"""Reproduce docs/evaluation.json from the bundled Net3 benchmark.

Runs the Python core (subset-rate hydraulics + household tank twin +
TANAWUB greedy/local search) on every bundled scenario: baselines,
cap-1 headline regime, schedule-only mode, cap relaxations,
greedy-only and unequal-hours ablations, seed sensitivity, and the
adapted-hydraulics before/after (subset rates vs own-zone-only
fixed rates).  Optimisations run in a process pool; results are
deterministic regardless of worker count.

Usage: python scripts/evaluate.py [--workers 4] [--quick]
--quick uses greedy-only search everywhere (smoke test; headline
numbers require the full run).
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tanawub.analytics import equity_summary, predictability, tanker_proxy
from tanawub.domain import (RULE_DEFICIT_FIRST, RULE_STATUS_QUO,
                            OptimiseConfig, Schedule)
from tanawub.hydraulics import bundled_scenario, load_bundled
from tanawub.tanawub import baseline_equal2, baseline_equal4, optimise
from tanawub.twin import Twin

CACHE, DIURNAL, RAW = load_bundled()
MAIN_SCENARIOS = ["hetero1500", "uniform1500", "hetero1000"]
SEED_SCENARIOS = ["hetero1500_seed7", "hetero1500_seed99",
                  "hetero1500_seed12345"]


def twin_for(name: str, cache=CACHE) -> Twin:
    return Twin(bundled_scenario(name, RAW), cache, DIURNAL, weeks=6)


def _optimise_task(task):
    label, scenario, kwargs = task
    twin = twin_for(scenario)
    result = optimise(twin, OptimiseConfig(**kwargs))
    out = result.to_dict()
    metrics, detail = twin.simulate(result.schedule,
                                    result.config.rule, detail=True)
    out["equity"] = equity_summary(detail["litres_per_capita_week"],
                                   twin.scenario.pop)
    out["predictability"] = predictability(result.schedule)
    out["tanker_proxy"] = tanker_proxy(
        metrics.unmet_litres_per_capita_week, sum(twin.scenario.pop))
    print(f"done {label}: worst10 {out['metrics']['worst10']} "
          f"unmet {out['metrics']['unmet']} "
          f"({out['evaluations']} evals, {out['runtime_seconds']}s)",
          flush=True)
    return label, scenario, out


def cheap_sims(name: str) -> dict:
    twin = twin_for(name)
    pop = sum(twin.scenario.pop)
    out = {}
    for label, schedule, rule in [
            ("baseline_equal2_statusquo", baseline_equal2(),
             RULE_STATUS_QUO),
            ("strong_equal4_deficit", baseline_equal4(),
             RULE_DEFICIT_FIRST)]:
        metrics, detail = twin.simulate(schedule, rule, detail=True)
        out[label] = {
            "schedule": schedule.to_dict(), "metrics": metrics.to_dict(),
            "equity": equity_summary(detail["litres_per_capita_week"],
                                     twin.scenario.pop),
            "tanker_proxy": tanker_proxy(
                metrics.unmet_litres_per_capita_week, pop)}
    prev_raw = RAW["prev_schedules"].get(name)
    if prev_raw:
        prev = Schedule.from_dict(prev_raw)
        # Adapted hydraulics before/after: the same overlapping
        # rotation scored under true subset rates vs the
        # own-zone-only fixed-rate model it was designed under.
        true_m = twin.simulate(prev, RULE_DEFICIT_FIRST)
        own_twin = twin_for(name, CACHE.own_zone_only())
        own_m = own_twin.simulate(prev, RULE_DEFICIT_FIRST)
        out["prev_opt_true_hydraulics"] = {
            "schedule": prev.to_dict(), "metrics": true_m.to_dict()}
        out["prev_opt_own_zone_only_rates"] = {
            "metrics": own_m.to_dict(),
            "worst10_overstatement_pct": round(
                100.0 * (own_m.worst_decile_litres_per_capita_week
                         / true_m.worst_decile_litres_per_capita_week
                         - 1.0), 2)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int,
                        default=min(4, os.cpu_count() or 1))
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out", default=str(
        Path(__file__).resolve().parent.parent
        / "docs" / "evaluation.json"))
    args = parser.parse_args()
    started = time.perf_counter()
    local = not args.quick

    tasks = []
    for name in MAIN_SCENARIOS:
        tasks += [
            ("opt_cap1_deficit", name,
             dict(cap=1, rule=RULE_DEFICIT_FIRST, local_search=local)),
            ("opt_cap1_statusquo_schedule_only", name,
             dict(cap=1, rule=RULE_STATUS_QUO, local_search=local)),
            ("opt_cap2_deficit", name,
             dict(cap=2, rule=RULE_DEFICIT_FIRST, local_search=local)),
            ("opt_cap4_deficit", name,
             dict(cap=4, rule=RULE_DEFICIT_FIRST, local_search=local)),
            ("ablation_greedy_only_cap1_deficit", name,
             dict(cap=1, rule=RULE_DEFICIT_FIRST, local_search=False)),
        ]
    tasks.append(("ablation_unequal_hours_cap1_deficit", "hetero1500",
                  dict(cap=1, rule=RULE_DEFICIT_FIRST,
                       blocks_per_zone=None, max_blocks_per_zone=6,
                       total_blocks=16, local_search=local)))
    for name in SEED_SCENARIOS:
        tasks += [
            ("opt_cap1_deficit", name,
             dict(cap=1, rule=RULE_DEFICIT_FIRST, local_search=local)),
            ("opt_cap1_statusquo_schedule_only", name,
             dict(cap=1, rule=RULE_STATUS_QUO, local_search=local)),
        ]

    scenarios = {name: cheap_sims(name)
                 for name in MAIN_SCENARIOS + SEED_SCENARIOS}
    # Checkpoint each finished optimisation so an interrupted run
    # resumes instead of restarting (deleted on success).
    checkpoint = Path(args.out).parent / ".evaluation-checkpoint.json"
    done = {}
    if checkpoint.exists() and not args.quick:
        done = json.loads(checkpoint.read_text(encoding="utf-8"))
        print(f"resuming: {len(done)} optimisations checkpointed",
              flush=True)
    pending = [t for t in tasks if f"{t[1]}|{t[0]}" not in done]
    results = [(label, name, out) for key, out in done.items()
               for name, label in [key.split("|", 1)]]
    if pending:
        if args.workers > 1:
            pool = mp.get_context("fork").Pool(args.workers)
            iterator = pool.imap_unordered(_optimise_task, pending)
        else:
            pool = None
            iterator = map(_optimise_task, pending)
        for label, name, out in iterator:
            results.append((label, name, out))
            if not args.quick:
                done[f"{name}|{label}"] = out
                checkpoint.write_text(json.dumps(done),
                                      encoding="utf-8")
        if pool is not None:
            pool.close(); pool.join()
    for label, name, out in results:
        scenarios[name][label] = out

    # Fill-rule ablation on the identical cap-1 rotation: how much of
    # the gain is the schedule, how much the deficit-first inlet?
    for name in MAIN_SCENARIOS:
        twin = twin_for(name)
        sched = Schedule.from_dict(
            scenarios[name]["opt_cap1_deficit"]["schedule"])
        m = twin.simulate(sched, RULE_STATUS_QUO)
        scenarios[name]["cap1_schedule_statusquo_fill"] = {
            "metrics": m.to_dict()}

    summary = {}
    for name in MAIN_SCENARIOS + SEED_SCENARIOS:
        s = scenarios[name]
        strong = s["strong_equal4_deficit"]["metrics"]
        base = s["baseline_equal2_statusquo"]["metrics"]
        cap1 = s["opt_cap1_deficit"]["metrics"]
        sched_only = s["opt_cap1_statusquo_schedule_only"]["metrics"]
        summary[name] = {
            "cap1_worst10_vs_strong_pct": round(
                100.0 * (cap1["worst10"] / strong["worst10"] - 1), 1),
            "cap1_unmet_vs_strong_pct": round(
                100.0 * (cap1["unmet"] / strong["unmet"] - 1), 1),
            "cap1_worst10_vs_baseline_pct": round(
                100.0 * (cap1["worst10"] / base["worst10"] - 1), 1),
            "schedule_only_worst10_vs_baseline_pct": round(
                100.0 * (sched_only["worst10"] / base["worst10"] - 1), 1),
        }

    evaluation = {
        "benchmark": {
            "network": "EPANET Net3 (benchmark network, not an Arab "
                       "utility network; no pilot)",
            "hydraulics": "WNTR 1.5.0 pressure-dependent demand "
                          "(Wagner), 35 m required pressure, subset "
                          "rates for all 15 active-zone masks",
            "households": "59 junctions x 40 representative households, "
                          "modelled tank capacities (see provenance)",
            "provenance": RAW["provenance"],
            "need_litres_per_capita_day": 65,
            "weeks": 6,
            "zone_hours_per_zone": 8,
            "objective": "worst10 - 0.5 * unmet (L/capita/week)",
            "quick_mode": args.quick,
        },
        "hydraulic_interaction_own_vs_all_on":
            CACHE.interaction_report(),
        "scenarios": scenarios,
        "summary": summary,
        "runtime_seconds_total": round(time.perf_counter() - started, 1),
        "workers": args.workers,
    }
    Path(args.out).write_text(
        json.dumps(evaluation, indent=2, ensure_ascii=False),
        encoding="utf-8")
    checkpoint.unlink(missing_ok=True)
    print(f"wrote {args.out} in "
          f"{evaluation['runtime_seconds_total']}s")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
