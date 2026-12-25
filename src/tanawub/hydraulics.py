"""Hydraulics layer: subset-rate cache.

Full EPANET/WNTR simulation inside a schedule search is far too slow
(thousands of candidate rotations).  Tanawub instead precomputes,
once per network, the pressure-dependent delivery rate at every
junction for every subset of simultaneously active zones (2^Z masks;
15 non-empty masks for 4 zones).  A candidate rotation then reads
rates from the cache, and overlapping zones pay the true hydraulic
interaction instead of an own-zone-only approximation.

The bundled cache is the EPANET Net3 benchmark network simulated with
WNTR 1.5.0, pressure-dependent demand (Wagner equation) at 35 m
required pressure.  ``scripts/ingest_wntr.py`` regenerates a cache
for another network; WNTR is an ingest-time tool, never a runtime
dependency.  Net3 is a benchmark network, not an Arab utility's
network, and no pilot claim is made from it.
"""
from __future__ import annotations

import json
from pathlib import Path

from .domain import (InputContractError, Scenario,
                     require_finite_number, validate_zone_j)

_DATA = Path(__file__).parent / "data" / "benchmark-net3.json"


class RateCache:
    """Delivery rates (L/h) per junction per active-zone mask."""

    def __init__(self, rates_lph: list[list[float]], zone_j: list[int],
                 junctions: list[str] | None = None,
                 pressure_m: list[list[float]] | None = None,
                 provenance: str = ""):
        self.n_zones = validate_zone_j(zone_j)
        self.zone_j = list(zone_j)
        self.n_junctions = len(zone_j)
        if junctions is None:
            junctions = [str(i) for i in range(self.n_junctions)]
        if not isinstance(junctions, (list, tuple)) \
                or len(junctions) != self.n_junctions \
                or any(not isinstance(j, str) or not j
                       for j in junctions):
            raise InputContractError(
                "junctions must be a list of non-empty id strings, "
                "one per junction")
        if len(set(junctions)) != len(junctions):
            dupes = sorted({j for j in junctions
                            if list(junctions).count(j) > 1})
            raise InputContractError(
                f"duplicate junction id(s) {dupes}: junction "
                "identity must be unique or rates attach to the "
                "wrong junction")
        self.junctions = list(junctions)
        if not isinstance(rates_lph, (list, tuple)):
            raise InputContractError(
                "rates_lph must be a list of mask rows")
        if len(rates_lph) != (1 << self.n_zones):
            raise InputContractError(
                f"expected {1 << self.n_zones} mask rows, "
                f"got {len(rates_lph)}")
        for mask, row in enumerate(rates_lph):
            if not isinstance(row, (list, tuple)) \
                    or len(row) != self.n_junctions:
                raise InputContractError(
                    "rate row length != junction count")
            for j, rate in enumerate(row):
                if require_finite_number(
                        rate, f"rate mask {mask} junction "
                        f"{self.junctions[j]}") < 0:
                    raise InputContractError(
                        f"rate mask {mask} junction "
                        f"{self.junctions[j]} must be >= 0 (a "
                        "negative or NaN rate is silently treated "
                        "as a dry junction)")
        self.rates = rates_lph
        if pressure_m is not None:
            if not isinstance(pressure_m, (list, tuple)) \
                    or len(pressure_m) != (1 << self.n_zones) \
                    or any(not isinstance(row, (list, tuple))
                           or len(row) != self.n_junctions
                           for row in pressure_m):
                raise InputContractError(
                    "pressure_m shape must match rates_lph")
            for row in pressure_m:
                for value in row:
                    if require_finite_number(value, "pressure") < 0:
                        raise InputContractError(
                            "pressure values must be >= 0")
        self.pressure = pressure_m
        self.provenance = provenance

    def zone_total(self, mask: int, zone: int) -> float:
        return sum(self.rates[mask][j] for j in range(self.n_junctions)
                   if self.zone_j[j] == zone)

    def interaction_report(self) -> list[dict]:
        """Own-zone-only vs all-zones-on delivery per zone.

        Quantifies the adapted-hydraulics correction: a fixed-rate /
        own-zone-only model overstates what a zone receives when
        other zones are open at the same time.
        """
        full = (1 << self.n_zones) - 1
        rows = []
        for z in range(self.n_zones):
            own = self.zone_total(1 << z, z)
            all_on = self.zone_total(full, z)
            rows.append({
                "zone": z,
                "junctions": sum(1 for zz in self.zone_j if zz == z),
                "own_zone_only_m3h": round(own / 1000.0, 1),
                "all_zones_on_m3h": round(all_on / 1000.0, 1),
                "all_on_change_pct": round(
                    100.0 * (all_on / own - 1.0), 2) if own else None,
            })
        return rows

    def own_zone_only(self) -> "RateCache":
        """Fixed-rate comparator cache: each junction always receives
        its own-zone-only rate whenever its zone is active, ignoring
        hydraulic interaction (the pre-adaptation baseline)."""
        rates = []
        for mask in range(1 << self.n_zones):
            row = []
            for j in range(self.n_junctions):
                z = self.zone_j[j]
                row.append(self.rates[1 << z][j] if mask >> z & 1 else 0.0)
            rates.append(row)
        return RateCache(rates, self.zone_j, self.junctions,
                         provenance="own-zone-only fixed-rate comparator "
                                    "derived from subset cache")


def load_bundled() -> tuple[RateCache, list[float], dict]:
    """Load the bundled Net3 benchmark: (cache, diurnal, raw dict)."""
    raw = json.loads(_DATA.read_text(encoding="utf-8"))
    cache = RateCache(raw["rates_lph"], raw["zone_j"], raw["junctions"],
                      raw.get("pressure_m"), raw.get("provenance", ""))
    return cache, list(raw["diurnal"]), raw


def bundled_scenario(name: str, raw: dict | None = None) -> Scenario:
    """Build a bundled household scenario by name.

    Scenarios: hetero1500 / uniform1500 / hetero1000 (median tank
    1500/1500/1000 L; hetero = lognormal spread with zone factors)
    and hetero1500_seed{7,99,12345} sensitivity draws.
    """
    if raw is None:
        _, _, raw = load_bundled()
    caps = raw["tank_cap_litres"].get(name)
    if caps is None:
        raise KeyError(
            f"unknown scenario {name!r}; have "
            f"{sorted(raw['tank_cap_litres'])}")
    h_per_j = int(raw["households_per_junction"])
    persons = float(raw["persons_per_household"])
    pop: list[float] = []
    hh: list[float] = []
    for p in raw["pop_per_representative_household"]:
        pop.extend([float(p)] * h_per_j)
        hh.extend([float(p) / persons] * h_per_j)
    scenario = Scenario(
        name=name, zone_j=list(raw["zone_j"]),
        tank_cap=[float(c) for c in caps], pop=pop, hh=hh,
        households_per_junction=h_per_j, persons_per_household=persons,
        need_litres_per_capita_day=float(
            raw["need_litres_per_capita_day"]),
        provenance=raw.get("provenance", ""))
    scenario.validate()
    return scenario


def bundled_scenario_names(raw: dict | None = None) -> list[str]:
    if raw is None:
        _, _, raw = load_bundled()
    return sorted(raw["tank_cap_litres"])
