"""Scenario ingest: user-supplied networks/scenarios as JSON.

A scenario file carries a subset-rate cache (from
``scripts/ingest_wntr.py`` or a utility's own hydraulic model), the
diurnal pattern, and household tank capacities.  Aggregate data
only: no household identity exists in the schema.

Since 0.4.0 ingest is strict: unknown/typo keys, missing keys and
mistyped values are refused by name (InputContractError) instead of
being silently coerced (``int(0.9)`` zone, ``float("65")`` need) or
defaulted.
"""
from __future__ import annotations

import json
from pathlib import Path

from .domain import (InputContractError, Scenario,
                     require_finite_number)
from .hydraulics import RateCache

_ALLOWED_KEYS = {
    "name", "provenance", "junctions", "zone_j", "rates_lph",
    "pressure_m", "diurnal", "households_per_junction",
    "persons_per_household", "need_litres_per_capita_day",
    "pop_per_representative_household", "tank_cap_litres", "pop",
}
_REQUIRED_KEYS = {"zone_j", "rates_lph", "diurnal", "tank_cap_litres"}


def load_scenario_file(path: str | Path):
    """Return (Scenario, RateCache, diurnal) from a scenario JSON."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return scenario_from_dict(raw)


def scenario_from_dict(raw: dict):
    if not isinstance(raw, dict):
        raise InputContractError("scenario must be a JSON object")
    unknown = sorted(set(raw) - _ALLOWED_KEYS)
    if unknown:
        raise InputContractError(
            f"unknown scenario key(s) {unknown}: a typo key would "
            "silently fall back to defaults")
    missing = sorted(_REQUIRED_KEYS - set(raw))
    if missing:
        raise InputContractError(
            f"scenario is missing required key(s) {missing}")
    if "pop_per_representative_household" not in raw \
            and "pop" not in raw:
        raise InputContractError(
            "scenario needs pop_per_representative_household or pop")
    zone_j = raw["zone_j"]
    cache = RateCache(raw["rates_lph"], zone_j,
                      raw.get("junctions"),
                      raw.get("pressure_m"),
                      raw.get("provenance", ""))
    h_per_j = raw.get("households_per_junction", 40)
    persons = raw.get("persons_per_household", 5.0)
    caps = raw["tank_cap_litres"]
    if not isinstance(caps, (list, tuple)):
        raise InputContractError("tank_cap_litres must be a list")
    # persons/h_per_j type+range are enforced by Scenario.validate;
    # check them here too because hh derivation divides by persons.
    persons_value = require_finite_number(persons,
                                          "persons_per_household")
    if persons_value <= 0:
        raise InputContractError(
            "persons_per_household must be positive")
    if isinstance(h_per_j, bool) or not isinstance(h_per_j, int) \
            or h_per_j < 1:
        raise InputContractError(
            "households_per_junction must be an integer >= 1")
    # Resource envelope (0.9.0): check supplied lengths against
    # junctions x households_per_junction BEFORE extending pop/hh,
    # so a huge households_per_junction integer cannot amplify
    # into allocation ahead of the length contract (measured on
    # 0.8.0: 2,000,000 with one tank capacity allocated both lists
    # before refusing).  Allocation stays proportional to input.
    expected_households = len(zone_j) * h_per_j
    if len(caps) != expected_households:
        raise InputContractError(
            "tank_cap_litres length "
            f"{len(caps)} != junctions x households_per_junction "
            f"({len(zone_j)} x {h_per_j}); refusing before any "
            "list extension")
    if "pop" in raw and isinstance(raw["pop"], (list, tuple)) \
            and len(raw["pop"]) != expected_households:
        raise InputContractError(
            f"pop length {len(raw['pop'])} != junctions x "
            f"households_per_junction ({expected_households})")
    if "pop_per_representative_household" in raw:
        per_junction = raw["pop_per_representative_household"]
        if not isinstance(per_junction, (list, tuple)) \
                or len(per_junction) != len(zone_j):
            raise InputContractError(
                "pop_per_representative_household must have one "
                "entry per junction")
        pop, hh = [], []
        for p in per_junction:
            value = require_finite_number(
                p, "pop_per_representative_household entry")
            if value < 0:
                raise InputContractError(
                    "pop_per_representative_household entries must "
                    "be >= 0")
            pop.extend([value] * h_per_j)
            hh.extend([value / persons_value] * h_per_j)
    else:
        if not isinstance(raw["pop"], (list, tuple)):
            raise InputContractError("pop must be a list")
        pop = [require_finite_number(p, "pop entry")
               for p in raw["pop"]]
        hh = [p / persons_value for p in pop]
    scenario = Scenario(
        name=raw.get("name", "custom"), zone_j=list(zone_j),
        tank_cap=list(caps), pop=pop, hh=hh,
        households_per_junction=h_per_j,
        persons_per_household=persons,
        need_litres_per_capita_day=raw.get(
            "need_litres_per_capita_day", 65.0),
        provenance=raw.get("provenance", ""))
    scenario.validate()
    diurnal = raw["diurnal"]
    if not isinstance(diurnal, (list, tuple)) or len(diurnal) != 24:
        raise InputContractError("diurnal must have 24 entries")
    for entry in diurnal:
        if require_finite_number(entry, "diurnal entry") < 0:
            raise InputContractError("diurnal entries must be >= 0")
    if sum(diurnal) <= 0:
        raise InputContractError("diurnal pattern must sum positive")
    return scenario, cache, list(diurnal)
