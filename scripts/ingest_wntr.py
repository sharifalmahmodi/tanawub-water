"""Build a Tanawub subset-rate cache from an EPANET network (WNTR).

Ingest-time only: requires ``pip install wntr`` in the environment
running this script.  The Tanawub runtime never depends on WNTR.

Method (same as the bundled Net3 cache): for every non-empty subset
of zones, set base demand x fill multiplier at junctions of active
zones and zero elsewhere, run pressure-dependent demand (Wagner)
at the required pressure, and record mean delivered rate (L/h) and
pressure per junction.  Zone assignment: junction elevation
quartiles by default, or a JSON map {junction: zone}.

Usage:
  python scripts/ingest_wntr.py network.inp --zones 4 \
      --out scenario.json [--zone-map zones.json] \
      [--required-pressure 35] [--fill-multiplier 6]
Then add tank capacities / population to the JSON (see examples/)
or pass --tank-median to generate a modelled hetero scenario.
"""
from __future__ import annotations

import argparse
import json
import random


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("network")
    parser.add_argument("--zones", type=int, default=4)
    parser.add_argument("--out", default="scenario.json")
    parser.add_argument("--zone-map")
    parser.add_argument("--required-pressure", type=float, default=35.0)
    parser.add_argument("--fill-multiplier", type=float, default=6.0)
    parser.add_argument("--tank-median", type=float, default=1500.0)
    parser.add_argument("--households-per-junction", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261221)
    args = parser.parse_args()

    import wntr  # ingest-time dependency only

    wn = wntr.network.WaterNetworkModel(args.network)
    names = [n for n in wn.junction_name_list
             if wn.get_node(n).base_demand > 0]
    elev = {n: wn.get_node(n).elevation for n in names}
    if args.zone_map:
        zone_of = json.load(open(args.zone_map, encoding="utf-8"))
        zone_j = [int(zone_of[n]) for n in names]
    else:
        ordered = sorted(names, key=lambda n: elev[n])
        zone_j = [0] * len(names)
        for rank, n in enumerate(ordered):
            zone_j[names.index(n)] = min(
                args.zones - 1, rank * args.zones // len(names))

    n_masks = 1 << args.zones
    rates = [[0.0] * len(names) for _ in range(n_masks)]
    pressure = [[0.0] * len(names) for _ in range(n_masks)]
    for mask in range(1, n_masks):
        w = wntr.network.WaterNetworkModel(args.network)
        w.options.time.duration = 6 * 3600
        w.options.time.hydraulic_timestep = 3600
        w.options.hydraulic.demand_model = "PDD"
        w.options.hydraulic.required_pressure = args.required_pressure
        w.options.hydraulic.minimum_pressure = 0.0
        for i, name in enumerate(names):
            node = w.get_node(name)
            ts = node.demand_timeseries_list[0]
            ts.base_value = (node.base_demand * args.fill_multiplier
                             if mask >> zone_j[i] & 1 else 0.0)
            ts.pattern_name = None
        res = wntr.sim.EpanetSimulator(w).run_sim()
        demand = res.node["demand"][names].iloc[1:].mean()
        press = res.node["pressure"][names].iloc[1:].mean()
        for i, name in enumerate(names):
            rates[mask][i] = float(demand[name]) * 3600 * 1000
            pressure[mask][i] = float(press[name])
        print(f"mask {mask:0{args.zones}b} done")

    rng = random.Random(args.seed)
    zone_elev = []
    for z in range(args.zones):
        vals = [elev[names[i]] for i in range(len(names))
                if zone_j[i] == z]
        zone_elev.append(sum(vals) / max(len(vals), 1))
    rank = sorted(range(args.zones), key=lambda z: zone_elev[z])
    factors = [1.0] * args.zones
    for r, z in enumerate(rank):
        factors[z] = 1.2 - 0.2 * r
    caps = []
    for i in range(len(names)):
        for _ in range(args.households_per_junction):
            caps.append(round(args.tank_median * factors[zone_j[i]]
                              * rng.lognormvariate(0, 0.45), 1))
    pop = [round(wn.get_node(n).base_demand * 86400 / 0.150
                 / args.households_per_junction, 6) for n in names]
    diurnal_raw = [.02, .015, .01, .01, .015, .03, .06, .07, .06, .05,
                   .045, .045, .05, .045, .04, .04, .045, .055, .065,
                   .06, .05, .04, .03, .02]
    total = sum(diurnal_raw)
    out = {
        "name": "custom-wntr",
        "provenance": f"WNTR PDD subset rates from {args.network} at "
                      f"{args.required_pressure} m required pressure; "
                      "tank capacities modelled lognormal, not "
                      "surveyed.",
        "junctions": names, "zone_j": zone_j,
        "rates_lph": [[round(x, 2) for x in row] for row in rates],
        "pressure_m": [[round(x, 2) for x in row] for row in pressure],
        "diurnal": [d / total for d in diurnal_raw],
        "households_per_junction": args.households_per_junction,
        "persons_per_household": 5,
        "need_litres_per_capita_day": 65,
        "pop_per_representative_household": pop,
        "tank_cap_litres": caps,
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh)
    print(f"wrote {args.out}: {len(names)} junctions, "
          f"{args.zones} zones, {len(caps)} representative households")


if __name__ == "__main__":
    main()
