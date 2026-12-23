"""Diurnal-pattern misspecification robustness (0.3.2).

robustness.py perturbs need level, tank scale and delivery rate, but
not the SHAPE of the diurnal demand pattern the rotation was optimised
under.  Pre-registered 2026-12-23 before running: fixed published
hetero1500 schedules, five shape variants with the same daily total
(shift +6h/-6h, flat, peaked-squared, inverted 12h); pass = cap-1
worst-decile above strong equal4 on all five and mean gain >= +15%.
Measured: gains +27.3..+28.3%, mean +27.9% (in-sample +28.3%), unmet
lower than strong on every variant; schedule-only +2.1..+3.6%.

Usage: python scripts/diurnal_robustness.py
(writes docs/diurnal-robustness.json)
"""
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
scheds = {l: (Schedule.from_dict(EV["scenarios"]["hetero1500"][l]["schedule"]), r)
          for l, r in ARMS}
d = DIURNAL
variants = {
    "base": d,
    "shift_plus6h": d[-6:] + d[:-6],
    "shift_minus6h": d[6:] + d[:6],
    "flat": [1.0] * 24,
    "peaked_squared": [x * x for x in d],
    "inverted_12h": d[12:] + d[:12],
}
out = {"design": "fixed published hetero1500 schedules; diurnal shape "
                 "misspecified, daily total unchanged; no re-optimisation",
       "preregistered_pass": "cap1 worst10 > strong on all 5 non-base "
                             "variants and mean gain >= +15%",
       "variants": {}}
sc = bundled_scenario("hetero1500", RAW)
for name, pat in variants.items():
    twin = Twin(sc, CACHE, pat, weeks=6)
    rows = {l: twin.simulate(s, r).to_dict() for l, (s, r) in scheds.items()}
    strong = rows["strong_equal4_deficit"]["worst10"]
    for l in rows:
        rows[l]["worst10_vs_strong_pct"] = round(
            100.0 * (rows[l]["worst10"] / strong - 1.0), 1)
    out["variants"][name] = rows
    print(name, {k: (v["worst10"], v["unmet"], v["worst10_vs_strong_pct"])
                 for k, v in rows.items()}, flush=True)
gains = [out["variants"][n]["opt_cap1_deficit"]["worst10_vs_strong_pct"]
         for n in variants if n != "base"]
out["nonbase_gains_pct"] = gains
out["mean_nonbase_gain_pct"] = round(sum(gains) / len(gains), 1)
out["pass"] = all(g > 0 for g in gains) and out["mean_nonbase_gain_pct"] >= 15
(ROOT / "docs" / "diurnal-robustness.json").write_text(
    json.dumps(out, indent=1) + "\n")
print("gains", gains, "mean", out["mean_nonbase_gain_pct"], "pass", out["pass"])
