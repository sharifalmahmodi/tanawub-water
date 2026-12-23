"""Cross-network generalisation check on a second EPANET network.

Reproduces docs/cross-network.json (Net2).  Build the scenario first
with scripts/ingest_wntr.py (WNTR is ingest-time only), then:

  python scripts/cross_network.py scenario.json [--out results.json]

Protocol is identical to the Net3 headline and was pre-registered
before the Net2 run (2026-12-23): 4 elevation-quartile zones, PDD
35 m, fill x6, hetero1500 tanks, need 65 L/capita/day, 6-week twin,
cap-1 deficit-first vs strong equal4 deficit-first, schedule-only vs
status-quo equal2, greedy-only ablation, guarded optimiser.  No
hyperparameters are tuned on the second network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tanawub.domain import (RULE_DEFICIT_FIRST, RULE_STATUS_QUO,
                            OptimiseConfig, Scenario)
from tanawub.hydraulics import RateCache
from tanawub.tanawub import (baseline_equal2, baseline_equal4, optimise,
                             optimise_guarded)
from tanawub.twin import Twin


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", help="scenario JSON from ingest_wntr.py")
    parser.add_argument("--out", default="cross-network-results.json")
    parser.add_argument("--network-label", default="second EPANET network")
    args = parser.parse_args()

    raw = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
    cache = RateCache(raw["rates_lph"], raw["zone_j"], raw["junctions"],
                      raw.get("pressure_m"), raw.get("provenance", ""))
    h_per_j = int(raw["households_per_junction"])
    persons = float(raw["persons_per_household"])
    pop: list[float] = []
    hh: list[float] = []
    for p in raw["pop_per_representative_household"]:
        pop.extend([float(p)] * h_per_j)
        hh.extend([float(p) / persons] * h_per_j)
    scenario = Scenario(
        name="cross-network", zone_j=list(raw["zone_j"]),
        tank_cap=[float(c) for c in raw["tank_cap_litres"]],
        pop=pop, hh=hh, households_per_junction=h_per_j,
        persons_per_household=persons,
        need_litres_per_capita_day=float(
            raw["need_litres_per_capita_day"]),
        provenance=raw.get("provenance", ""))
    scenario.validate()
    twin = Twin(scenario, cache, list(raw["diurnal"]), weeks=6)

    out = {"network": args.network_label,
           "protocol": "pre-registered 2026-12-23, identical to Net3 "
                       "headline; PDD 35 m, fill x6, hetero1500, "
                       "need 65, 6-week twin",
           "interaction": cache.interaction_report(), "arms": {}}

    def record(label, schedule, rule, extra=None):
        metrics = twin.simulate(schedule, rule)
        out["arms"][label] = {"metrics": metrics.to_dict(),
                              "schedule": schedule.to_dict(),
                              **(extra or {})}
        print(label, metrics.to_dict(), flush=True)

    record("baseline_equal2_statusquo", baseline_equal2(),
           RULE_STATUS_QUO)
    record("strong_equal4_deficit", baseline_equal4(),
           RULE_DEFICIT_FIRST)
    for label, cfg in [
            ("opt_cap1_deficit",
             OptimiseConfig(cap=1, rule=RULE_DEFICIT_FIRST,
                            local_search=True)),
            ("opt_cap1_statusquo_schedule_only",
             OptimiseConfig(cap=1, rule=RULE_STATUS_QUO,
                            local_search=True)),
            ("ablation_greedy_only_cap1_deficit",
             OptimiseConfig(cap=1, rule=RULE_DEFICIT_FIRST,
                            local_search=False))]:
        result = optimise(twin, cfg)
        record(label, result.schedule, cfg.rule,
               {"evaluations": result.evaluations,
                "runtime_seconds": round(result.runtime_seconds, 2)})
    guarded = optimise_guarded(
        twin, OptimiseConfig(cap=1, rule=RULE_DEFICIT_FIRST,
                             local_search=True))
    record("guarded_cap1_deficit", guarded.schedule, RULE_DEFICIT_FIRST,
           {"selected": getattr(guarded, "selected", None),
            "evaluations": guarded.evaluations})

    arms = out["arms"]

    def pct(x, y):
        return round(100.0 * (x / y - 1), 1)

    out["summary"] = {
        "cap1_worst10_vs_strong_pct": pct(
            arms["opt_cap1_deficit"]["metrics"]["worst10"],
            arms["strong_equal4_deficit"]["metrics"]["worst10"]),
        "cap1_unmet_vs_strong_pct": pct(
            arms["opt_cap1_deficit"]["metrics"]["unmet"],
            arms["strong_equal4_deficit"]["metrics"]["unmet"]),
        "schedule_only_worst10_vs_baseline_pct": pct(
            arms["opt_cap1_statusquo_schedule_only"]["metrics"]["worst10"],
            arms["baseline_equal2_statusquo"]["metrics"]["worst10"]),
        "greedy_only_worst10":
            arms["ablation_greedy_only_cap1_deficit"]["metrics"]["worst10"],
        "full_worst10": arms["opt_cap1_deficit"]["metrics"]["worst10"],
    }
    out["preregistered_primary_pass"] = (
        out["summary"]["cap1_worst10_vs_strong_pct"] > 0
        and out["summary"]["cap1_unmet_vs_strong_pct"] <= 5.0)
    print(json.dumps(out["summary"], indent=2),
          "PRIMARY PASS:", out["preregistered_primary_pass"])
    Path(args.out).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
