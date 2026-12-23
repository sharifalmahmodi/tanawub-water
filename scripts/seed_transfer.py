"""Fixed-schedule household-seed transfer (out-of-sample households).

Seed sensitivity in evaluate.py re-optimises on each household draw.
This script asks the deployment question instead: the published
hetero1500 cap-1 rotation, applied UNCHANGED to three independent
household draws (seed7/99/12345), vs the strong equal4 baseline on
the same draws. Pre-registered 2026-12-23 before running: pass =
worst-decile above strong on all three seeds and mean gain >= +15%
(in-sample gain +28.3%). Measured: +28.0/+30.0/+28.4%, mean +28.8%,
unmet lower on all three seeds. Schedule-only transfer is weaker
(+0.6..+5.5%), printed in the output.

Usage: python scripts/seed_transfer.py  (writes docs/seed-transfer.json)
"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from tanawub.domain import RULE_DEFICIT_FIRST, RULE_STATUS_QUO, Schedule
from tanawub.hydraulics import bundled_scenario, load_bundled
from tanawub.twin import Twin

CACHE, DIURNAL, RAW = load_bundled()
EV = json.loads((ROOT / "docs" / "evaluation.json").read_text())
ARMS = [("strong_equal4_deficit", RULE_DEFICIT_FIRST),
        ("opt_cap1_deficit", RULE_DEFICIT_FIRST),
        ("opt_cap1_statusquo_schedule_only", RULE_STATUS_QUO)]

def main() -> None:
    scheds = {label: (Schedule.from_dict(
        EV["scenarios"]["hetero1500"][label]["schedule"]), rule)
        for label, rule in ARMS}
    out = {"design": "published hetero1500 schedules fixed, applied "
                     "unchanged to independent household draws; "
                     "no re-optimisation",
           "preregistered_pass": "cap1 worst10 > strong on all 3 "
                                 "seeds and mean gain >= +15%",
           "scenarios": {}}
    for name in ("hetero1500", "hetero1500_seed7",
                 "hetero1500_seed99", "hetero1500_seed12345"):
        twin = Twin(bundled_scenario(name, RAW), CACHE, DIURNAL, weeks=6)
        rows = {label: twin.simulate(s, rule).to_dict()
                for label, (s, rule) in scheds.items()}
        strong = rows["strong_equal4_deficit"]["worst10"]
        for label in rows:
            rows[label]["worst10_vs_strong_pct"] = round(
                100.0 * (rows[label]["worst10"] / strong - 1.0), 1)
        out["scenarios"][name] = rows
        print(name, {k: (v["worst10"], v["unmet"],
                         v["worst10_vs_strong_pct"])
                     for k, v in rows.items()}, flush=True)
    gains = [out["scenarios"][n]["opt_cap1_deficit"]
             ["worst10_vs_strong_pct"]
             for n in out["scenarios"] if "seed" in n]
    out["transfer_gains_pct"] = gains
    out["mean_transfer_gain_pct"] = round(sum(gains) / len(gains), 1)
    out["pass"] = all(g > 0 for g in gains) and \
        out["mean_transfer_gain_pct"] >= 15
    (ROOT / "docs" / "seed-transfer.json").write_text(
        json.dumps(out, indent=1) + "\n")
    print("gains", gains, "mean", out["mean_transfer_gain_pct"],
          "PASS" if out["pass"] else "FAIL")
    print("wrote docs/seed-transfer.json")

if __name__ == "__main__":
    main()
