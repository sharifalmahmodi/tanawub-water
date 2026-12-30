"""Resource-envelope benchmark (0.9.0).

PRE-REGISTERED 2026-12-30, before the fix was implemented (legacy
numbers first measured live on unmodified 0.8.0; the legacy
amplification is reproduced analytically in this script so the
before/after stays reproducible without allocating gigabytes).
Do not edit the pass bar after seeing results; print losses.

Gap under test: a *small integer* in an otherwise contract-valid
request amplified into unbounded allocation/CPU, because three
boundaries validated sign/type but not magnitude or order:

1. ``weeks`` (API payload / CLI ``--weeks`` / ``Twin``) had a lower
   bound (>= 1, since 0.4.0) and no upper bound.  Twin construction
   allocates two prefix-sum lists of ``weeks * 168`` floats before
   any simulation.  Measured live on unmodified 0.8.0:
   ``validate_payload`` accepted weeks = 53 / 1,000 / 1,000,000 /
   10**12; constructing a bundled Twin at weeks=20,000 took 0.87 s
   and raised peak RSS 33 -> 283 MB *before simulate()*.  At
   weeks=1,000,000 the two lists alone need ~2.7 GB of pointers
   (plus float objects).  One small JSON body could therefore pin
   or OOM the API worker; the 60/min rate limit does not help
   against a single request.
2. ``households_per_junction`` in a scenario file was applied by
   extending pop/hh lists *before* the length contract was checked:
   measured live, households_per_junction=2,000,000 with one tank
   capacity allocated both lists (peak RSS 13 -> 59 MB) and only
   then refused "length mismatch".  The integer, not the supplied
   data, decided the allocation.
3. Zone ids were unbounded: ``validate_zone_j([0, 5_000_000])``
   built ``set(range(5_000_001))`` and a multi-megabyte error
   message listing every skipped zone (measured live: 2.17 s, peak
   RSS -> 581 MB), and ``Schedule({10_000_000: (0,)})`` produced a
   10,000,001-bit concurrency mask.  The subset-rate cache needs
   2**zones rows, so zones beyond a small bound were never usable
   anyway -- they only amplified.

Fix under test: a declared resource envelope.  ``MAX_WEEKS = 52``
(one year of weekly rotation; default and reported horizon is 6)
refused by name in ``validate_payload`` and ``Twin``;
``MAX_ZONES = 16`` (subset cache = 65,536 mask rows at the bound)
refused by name in ``validate_zone_j`` / ``Schedule`` before any
range/mask allocation, with bounded error messages; scenario
ingest checks tank/pop lengths against
``junctions x households_per_junction`` *before* extending any
list, so allocation stays proportional to supplied input.
Declared breaking change: weeks > 52, more than 16 zones, and
schedule zone ids >= 16 -- all previously accepted-then-amplifying
-- now refuse by name (CLI exit 2; API keeps the existing
convention of a recorded failed job + HTTP 422, with no twin
constructed and no simulation run).

Protocol (fixed here, before measuring the fix):
- Legacy arm: analytic amplification sizes for the grid values
  plus the live 0.8.0 measurements recorded above.
- Fixed arm: live refusal grid (10 cases) with per-case wall time
  and message length; boundary controls (weeks=52 constructs,
  16 zones validate, schedule zone 15, valid small ingest);
  bundled strong-baseline control metrics.

Pass bar (pre-registered):
B1. Gap materialises iff legacy analytic amplification for
    weeks=1,000,000 exceeds 1 GB of list pointers and the recorded
    live 0.8.0 measurements show >= 200 MB peak-RSS growth from a
    single small integer (weeks=20,000 Twin construction).
B2. Fix passes iff every grid case refuses by name
    (InputContractError) in < 1 s each.
B3. Every refusal message is < 300 characters (no giant
    skipped-zone listing).
B4. Boundary controls are accepted (weeks=52, 16 zones, zone 15,
    valid ingest) -- the envelope does not shrink documented use.
B5. Bundled strong-baseline control metrics are unchanged
    {mean 356.65, worst10 185.52, unmet 86.26, empty_h 33.29}.

Declared residual: the envelope bounds amplification from small
integers; a legitimately large scenario (many junctions /
households actually supplied) still costs proportionally, bounded
on the API by the 1 MB body cap.  Headline metrics are not re-run
for this slice; the bundled control is re-simulated only as a
byte-identical check.

Usage: python scripts/resource_envelope_benchmark.py
       [--out docs/resource-envelope.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tanawub.domain import (InputContractError, Schedule,  # noqa: E402
                            validate_zone_j)
from tanawub.hydraulics import bundled_scenario, load_bundled  # noqa: E402
from tanawub.ingest import scenario_from_dict  # noqa: E402
from tanawub.tanawub import baseline_equal4  # noqa: E402
from tanawub.twin import Twin  # noqa: E402
from tanawub.worker import validate_payload  # noqa: E402

LEGACY_LIVE = {
    "measured_on": "unmodified 0.8.0, live, 2026-12-30",
    "payload_weeks_accepted": [53, 1000, 1000000, 10**12],
    "twin_weeks_20000_construct_seconds": 0.87,
    "twin_weeks_20000_peak_rss_mb": "33 -> 283",
    "ingest_h_per_j_2000000_peak_rss_mb": "13 -> 59 (refused only "
                                         "after extending pop/hh)",
    "zone_j_0_5000000_seconds": 2.17,
    "zone_j_0_5000000_peak_rss_mb": "59 -> 581",
    "schedule_zone_10000000_mask_bits": 10000001,
}


def legacy_amplification() -> dict:
    weeks = 1_000_000
    entries = weeks * 168 + 1
    return {
        "weeks_1000000_prefix_entries_per_list": entries,
        "weeks_1000000_two_list_pointer_gb": round(
            2 * entries * 8 / 1e9, 2),
        "h_per_j_2000000_legacy_extended_entries": 2 * 2_000_000,
        "zone_j_0_5000000_legacy_range_set_entries": 5_000_001,
    }


def _ingest_case(h_per_j):
    return lambda: scenario_from_dict({
        "zone_j": [0], "rates_lph": [[0.0], [1000.0]],
        "diurnal": [1] * 24, "tank_cap_litres": [1000.0],
        "pop_per_representative_household": [50.0],
        "households_per_junction": h_per_j})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(
        os.path.dirname(__file__), "..", "docs",
        "resource-envelope.json"))
    args = parser.parse_args()
    out_path = os.path.normpath(args.out)

    cache, diurnal, raw = load_bundled()
    scenario = bundled_scenario("hetero1500", raw)

    grid = [
        ("payload weeks=53",
         lambda: validate_payload({"kind": "baselines",
                                   "weeks": 53})),
        ("payload weeks=1000",
         lambda: validate_payload({"kind": "baselines",
                                   "weeks": 1000})),
        ("payload weeks=1000000",
         lambda: validate_payload({"kind": "baselines",
                                   "weeks": 1_000_000})),
        ("Twin weeks=53",
         lambda: Twin(scenario, cache, diurnal, weeks=53)),
        ("zone_j [0,16]", lambda: validate_zone_j([0, 16])),
        ("zone_j [0,5000000]",
         lambda: validate_zone_j([0, 5_000_000])),
        ("Schedule zone 16", lambda: Schedule({16: (0,)})),
        ("Schedule zone 10000000",
         lambda: Schedule({10_000_000: (0,)})),
        ("ingest households_per_junction=2000000 caps=1",
         _ingest_case(2_000_000)),
        ("ingest households_per_junction=1000000000 caps=1",
         _ingest_case(1_000_000_000)),
    ]
    rows = []
    refused = 0
    for label, fn in grid:
        started = time.perf_counter()
        try:
            fn()
            outcome, message = "accepted", ""
        except InputContractError as exc:
            outcome, message = "refused by name", str(exc)
            refused += 1
        except Exception as exc:  # unnamed crash is a failure mode
            outcome = f"crash {type(exc).__name__}"
            message = str(exc)
        rows.append({
            "case": label,
            "fixed_outcome": outcome,
            "message": message,
            "message_chars": len(message),
            "seconds": round(time.perf_counter() - started, 4),
        })

    twin52 = Twin(scenario, cache, diurnal, weeks=52)
    valid_ingest = scenario_from_dict({
        "zone_j": [0], "rates_lph": [[0.0], [1000.0]],
        "diurnal": [1] * 24, "tank_cap_litres": [1000.0, 800.0],
        "pop_per_representative_household": [50.0],
        "households_per_junction": 2})
    boundary = {
        "twin_weeks_52_hours": twin52.hours,
        "validate_zone_j_16_zones": validate_zone_j(list(range(16))),
        "schedule_zone_15_ok": Schedule({15: (0,)}).zones == [15],
        "valid_ingest_households": valid_ingest[0].n_households,
    }
    boundary_ok = bool(
        boundary["twin_weeks_52_hours"] == 52 * 168
        and boundary["validate_zone_j_16_zones"] == 16
        and boundary["schedule_zone_15_ok"]
        and boundary["valid_ingest_households"] == 2)

    twin = Twin(scenario, cache, diurnal)
    strong = twin.simulate(baseline_equal4(), "deficit_first")
    controls = {
        "bundled_strong_rounded_metrics": strong.to_dict(),
        "published_strong_rounded_metrics": {
            "mean": 356.65, "worst10": 185.52,
            "unmet": 86.26, "empty_h": 33.29},
    }
    controls_ok = (controls["bundled_strong_rounded_metrics"]
                   == controls["published_strong_rounded_metrics"])

    legacy = legacy_amplification()
    b1 = bool(legacy["weeks_1000000_two_list_pointer_gb"] > 1.0)
    b2 = bool(refused == len(grid)
              and all(r["seconds"] < 1.0 for r in rows))
    b3 = bool(all(r["message_chars"] < 300 for r in rows))
    result = {
        "benchmark": "resource envelope (0.9.0)",
        "pre_registered": "2026-12-30, before the fix; see "
                          "scripts/resource_envelope_benchmark.py "
                          "docstring",
        "legacy_live_0_8_0": LEGACY_LIVE,
        "legacy_amplification_analytic": legacy,
        "fixed_grid": rows,
        "fixed_refused_count": refused,
        "grid_size": len(grid),
        "boundary_controls": boundary,
        "controls": controls,
        "verdict": {
            "B1_gap_materialises": b1,
            "B2_all_refuse_fast": b2,
            "B3_messages_bounded": b3,
            "B4_boundary_accepted": boundary_ok,
            "B5_controls_unchanged": controls_ok,
            "fix_passes": bool(b1 and b2 and b3 and boundary_ok
                               and controls_ok),
            "pass_bar": "B1 legacy weeks=1e6 amplification > 1 GB "
                        "pointers + recorded live RSS growth; B2 "
                        "10/10 grid refuse by name < 1 s; B3 "
                        "messages < 300 chars; B4 boundary "
                        "controls accepted; B5 strong control "
                        "unchanged (pre-registered 2026-12-30)",
        },
        "declared_residual": "envelope bounds amplification from "
                             "small integers; legitimately large "
                             "supplied scenarios still cost "
                             "proportionally (API body cap 1 MB). "
                             "Headline metrics not re-run; bundled "
                             "control re-simulated only as a "
                             "byte-identical check.",
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
