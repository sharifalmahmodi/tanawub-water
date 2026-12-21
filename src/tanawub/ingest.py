"""Scenario ingest: user-supplied networks/scenarios as JSON.

A scenario file carries a subset-rate cache (from
``scripts/ingest_wntr.py`` or a utility's own hydraulic model), the
diurnal pattern, and household tank capacities.  Aggregate data
only: no household identity exists in the schema.
"""
from __future__ import annotations

import json
from pathlib import Path

from .domain import Scenario
from .hydraulics import RateCache


def load_scenario_file(path: str | Path):
    """Return (Scenario, RateCache, diurnal) from a scenario JSON."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return scenario_from_dict(raw)


def scenario_from_dict(raw: dict):
    zone_j = [int(z) for z in raw["zone_j"]]
    cache = RateCache(raw["rates_lph"], zone_j,
                      raw.get("junctions"),
                      raw.get("pressure_m"),
                      raw.get("provenance", ""))
    h_per_j = int(raw.get("households_per_junction", 40))
    persons = float(raw.get("persons_per_household", 5.0))
    caps = [float(c) for c in raw["tank_cap_litres"]]
    if "pop_per_representative_household" in raw:
        pop, hh = [], []
        for p in raw["pop_per_representative_household"]:
            pop.extend([float(p)] * h_per_j)
            hh.extend([float(p) / persons] * h_per_j)
    else:
        pop = [float(p) for p in raw["pop"]]
        hh = [p / persons for p in pop]
    scenario = Scenario(
        name=raw.get("name", "custom"), zone_j=zone_j, tank_cap=caps,
        pop=pop, hh=hh, households_per_junction=h_per_j,
        persons_per_household=persons,
        need_litres_per_capita_day=float(
            raw.get("need_litres_per_capita_day", 65.0)),
        provenance=raw.get("provenance", ""))
    scenario.validate()
    diurnal = [float(d) for d in raw["diurnal"]]
    if len(diurnal) != 24:
        raise ValueError("diurnal must have 24 entries")
    return scenario, cache, diurnal
