"""Robustness of the shipped rotation to model misspecification.

The headline optimisation assumes need 65 L/capita/day, modelled tank
sizes and the cached EPANET delivery rates.  A utility adopting a
rotation does not get to re-optimise when those inputs are wrong, so
this script holds the three published schedules fixed (strong
equal4 baseline, TANAWUB cap-1, TANAWUB schedule-only) and
re-simulates them under perturbed need, tank scale and delivery-rate
scale, one factor at a time plus combined adverse/favourable cases.
No re-optimisation: the question is whether the shipped rotation
keeps its worst-decile advantage when the model is wrong.

Usage: python scripts/robustness.py  (writes docs/robustness.json)
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tanawub.domain import RULE_DEFICIT_FIRST, RULE_STATUS_QUO, Schedule
from tanawub.hydraulics import RateCache, bundled_scenario, load_bundled
from tanawub.twin import Twin

CACHE, DIURNAL, RAW = load_bundled()
EVAL = json.loads((ROOT / "docs" / "evaluation.json").read_text())

SCHEDULES = [
    ("strong_equal4_deficit", RULE_DEFICIT_FIRST),
    ("opt_cap1_deficit", RULE_DEFICIT_FIRST),
    ("opt_cap1_statusquo_schedule_only", RULE_STATUS_QUO),
]

PERTURBATIONS = [
    ("base", {}),
    ("need_50", {"need": 50.0}),
    ("need_80", {"need": 80.0}),
    ("tank_x0.8", {"tank_scale": 0.8}),
    ("tank_x1.25", {"tank_scale": 1.25}),
    ("rate_x0.85", {"rate_scale": 0.85}),
    ("rate_x1.15", {"rate_scale": 1.15}),
    ("adverse_need80_tank0.8_rate0.85",
     {"need": 80.0, "tank_scale": 0.8, "rate_scale": 0.85}),
    ("favourable_need50_tank1.25_rate1.15",
     {"need": 50.0, "tank_scale": 1.25, "rate_scale": 1.15}),
]


def perturbed(scenario_name: str, p: dict):
    scenario = copy.deepcopy(bundled_scenario(scenario_name, RAW))
    if "need" in p:
        scenario.need_litres_per_capita_day = p["need"]
    if "tank_scale" in p:
        scenario.tank_cap = [c * p["tank_scale"]
                             for c in scenario.tank_cap]
    cache = CACHE
    if "rate_scale" in p:
        s = p["rate_scale"]
        cache = RateCache([[r * s for r in row] for row in CACHE.rates],
                          CACHE.zone_j, CACHE.junctions,
                          provenance=f"bundled cache x{s} (robustness)")
    return Twin(scenario, cache, DIURNAL, weeks=6)


def main() -> None:
    out = {"design": "fixed published schedules, no re-optimisation; "
                     "one-factor perturbations + combined cases",
           "scenarios": {}}
    for scenario_name in ("hetero1500", "hetero1000"):
        schedules = {}
        for label, rule in SCHEDULES:
            raw = EVAL["scenarios"][scenario_name][label]["schedule"]
            schedules[label] = (Schedule.from_dict(raw), rule)
        rows = {}
        for pname, p in PERTURBATIONS:
            twin = perturbed(scenario_name, p)
            rows[pname] = {}
            for label, (schedule, rule) in schedules.items():
                m = twin.simulate(schedule, rule)
                rows[pname][label] = m.to_dict()
            strong = rows[pname]["strong_equal4_deficit"]["worst10"]
            for label in schedules:
                w = rows[pname][label]["worst10"]
                rows[pname][label]["worst10_vs_strong_pct"] = round(
                    100.0 * (w / strong - 1.0), 1) if strong else None
            print(scenario_name, pname,
                  {k: (v["worst10"], v["unmet"],
                       v["worst10_vs_strong_pct"])
                   for k, v in rows[pname].items()}, flush=True)
        out["scenarios"][scenario_name] = rows
    (ROOT / "docs" / "robustness.json").write_text(
        json.dumps(out, indent=1) + "\n")
    print("wrote docs/robustness.json")


if __name__ == "__main__":
    main()
