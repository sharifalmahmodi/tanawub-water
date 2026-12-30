"""Household tank twin: hourly simulation of a weekly rotation.

Semantics (ported exactly from the validated C prototype used in the
2026-12-21 go/no-go experiments, which replicated the earlier Python
baselines to the printed digit):

* Horizon 6 weeks, hourly.  The rotation repeats every week; tanks
  start half full.  Six weeks washes out the initial condition while
  keeping search evaluations cheap.
* Household need 65 L/capita/day, 5 persons, distributed over the day
  by a diurnal pattern.  Need is drawn from the tank every hour;
  shortfall is *unmet* need, and an hour counts as *empty* when the
  shortfall exceeds 5% of that hour's need.
* During a supply hour, each junction's cached delivery rate (L/h,
  for the exact active-zone subset) is shared among its households
  by iterative water-filling (<= 6 rounds): shares are proportional
  to a weight, capped by each tank's room (headroom + this hour's
  need, so a household may also drink straight from the pipe).
  - status-quo weight: tank capacity (bigger tanks capture more --
    the inequity mechanism under heterogeneous storage);
  - deficit-first weight: headroom x (1.5 - fill fraction), so
    emptier and larger-deficit tanks are served first.  This needs
    a controllable inlet (valve/metering); the schedule-only mode
    keeps status-quo filling and claims only the rotation gain.
* Metrics are population-weighted weekly per-capita delivery, its
  worst decile, unmet need, and empty hours per household.

Speed: inactive stretches are drained in closed form with prefix
sums of hourly need (tank after a gap, unmet volume, and empty-hour
count via binary search on a monotone prefix array), so a full
6-week, 2,360-household simulation costs ~0.14 s in pure Python and
a greedy+local-search optimisation is minutes, not hours.  A naive
hourly reference simulator is kept for tests; the two agree to
floating-point noise.  One numerical guard is applied in both:
a tank within 1e-6 L of full is treated as full (the status-quo
weight does not vanish as headroom -> 0, so without the guard a
1e-12 L floating-point residue would flip a full tank back into
eligibility for a whole hour's room).
"""
from __future__ import annotations

from bisect import bisect_right

from .domain import (HOURS_PER_WEEK, MAX_WEEKS, RULES,
                     RULE_DEFICIT_FIRST,
                     InputContractError, Metrics, Scenario, Schedule,
                     require_finite_number, require_int)
from .hydraulics import RateCache

_HEAD_EPS = 1e-6  # litres; see module docstring


def validate_rule(rule: str) -> str:
    """Refuse unknown filling rules by name: before 0.4.0 a typo
    silently ran status-quo filling while reports echoed the typo."""
    if rule not in RULES:
        raise InputContractError(
            f"unknown filling rule {rule!r}; expected one of {RULES}")
    return rule


class Twin:
    """Reusable simulator bound to one scenario + rate cache."""

    def __init__(self, scenario: Scenario, cache: RateCache,
                 diurnal: list[float], weeks: int = 6):
        scenario.validate()
        if list(scenario.zone_j) != list(cache.zone_j):
            raise InputContractError(
                "scenario/cache zone mismatch: scenario zone_j "
                f"{list(scenario.zone_j)} != rate-cache zone_j "
                f"{list(cache.zone_j)}; rates would attach to the "
                "wrong junctions")
        require_int(weeks, "weeks")
        if weeks < 1:
            raise InputContractError(
                "weeks must be >= 1 (weeks=0 crashes, weeks<0 "
                "yields negative metrics)")
        if weeks > MAX_WEEKS:
            raise InputContractError(
                f"weeks {weeks} exceeds the {MAX_WEEKS}-week "
                "resource envelope (one year of weekly rotation; "
                "the twin allocates per-hour prefix sums, so an "
                "unbounded horizon is an unbounded allocation -- "
                "reported numbers use 6 weeks)")
        if not isinstance(diurnal, (list, tuple)) \
                or len(diurnal) != 24:
            raise InputContractError(
                "diurnal pattern must have 24 entries")
        for entry in diurnal:
            if require_finite_number(entry, "diurnal entry") < 0:
                raise InputContractError(
                    "diurnal entries must be >= 0 (a negative entry "
                    "breaks the monotone need prefix sums)")
        total = sum(diurnal)
        if total <= 0:
            raise InputContractError(
                "diurnal pattern must sum positive")
        self.scenario = scenario
        self.cache = cache
        self.weeks = weeks
        self.hours = weeks * HOURS_PER_WEEK
        persons = scenario.persons_per_household
        need_day = scenario.need_litres_per_capita_day * persons
        self.need_hour = [need_day * d / total for d in diurnal]
        # Prefix sums of hourly need and of cum[h] + 0.95*need[h]
        # (strictly increasing; used for empty-hour counting).
        cum = [0.0] * (self.hours + 1)
        a = [0.0] * self.hours
        for t in range(self.hours):
            nd = self.need_hour[t % 24]
            cum[t + 1] = cum[t] + nd
            a[t] = cum[t] + 0.95 * nd
        self._cum = cum
        self._a = a
        self._pop_sum = sum(scenario.pop)
        self._hh_sum = sum(scenario.hh)

    # -- filling ---------------------------------------------------
    def _fill_junction(self, j: int, remaining: float, need: float,
                       deficit: bool, tank: list[float],
                       delivered: list[float]) -> None:
        sc = self.scenario
        caps, hh = sc.tank_cap, sc.hh
        h_per_j = sc.households_per_junction
        lo = j * h_per_j
        hi = lo + h_per_j
        hh_j = hh[lo]
        caps_j = caps[lo:hi]
        tank_j = tank[lo:hi]
        take = [0.0] * h_per_j
        for _ in range(6):
            if remaining <= 1e-6:
                break
            w = [0.0] * h_per_j
            wsum = 0.0
            for ii in range(h_per_j):
                cap = caps_j[ii]
                tk = tank_j[ii]
                head = cap - tk
                if head <= _HEAD_EPS or head + need - take[ii] <= 1e-9:
                    continue
                wi = head * (1.5 - tk / cap) if deficit else cap
                w[ii] = wi
                wsum += wi
            if wsum <= 0:
                break
            used = 0.0
            scale = remaining / (wsum * hh_j)
            for ii in range(h_per_j):
                wi = w[ii]
                if wi <= 0:
                    continue
                room = caps_j[ii] - tank_j[ii] + need - take[ii]
                add = wi * scale
                if add > room:
                    add = room
                take[ii] += add
                used += add
            remaining -= used * hh_j
            if used <= 1e-9:
                break
        for ii in range(h_per_j):
            if take[ii]:
                tank_j[ii] += take[ii]
                delivered[lo + ii] += take[ii]
        tank[lo:hi] = tank_j

    def _fill_hour(self, mask: int, need: float, rule: str,
                   tank: list[float], delivered: list[float]) -> None:
        deficit = rule == RULE_DEFICIT_FIRST
        rrow = self.cache.rates[mask]
        for j in range(self.scenario.n_junctions):
            if rrow[j] > 0:
                self._fill_junction(j, rrow[j], need, deficit,
                                    tank, delivered)

    # -- main simulation -------------------------------------------
    def simulate(self, schedule: Schedule, rule: str,
                 detail: bool = False):
        """Simulate a rotation.  Returns Metrics, or (Metrics, detail)
        with per-household weekly litres-per-capita when detail=True.
        """
        validate_rule(rule)
        schedule.validate(self.scenario.n_zones)
        sc = self.scenario
        n = sc.n_households
        tank = [0.5 * c for c in sc.tank_cap]
        delivered = [0.0] * n
        unmet = [0.0] * n
        empty = [0.0] * n
        stamp = [0] * n  # tank[i] is valid at hour stamp[i] (lazy drain)
        cum, a = self._cum, self._a
        h_per_j = sc.households_per_junction
        deficit = rule == RULE_DEFICIT_FIRST
        rates = self.cache.rates
        # junctions with positive rate per mask, computed once
        active_junctions = {
            m: [j for j in range(sc.n_junctions) if rates[m][j] > 0]
            for m in set(schedule.mask_by_hour()) if m}
        mask = schedule.mask_by_hour()
        for t in range(self.hours):
            m = mask[t % HOURS_PER_WEEK]
            if not m:
                continue
            need = self.need_hour[t % 24]
            for j in active_junctions[m]:
                lo = j * h_per_j
                for i in range(lo, lo + h_per_j):
                    t0 = stamp[i]
                    if t0 < t:
                        gap = cum[t] - cum[t0]
                        tk = tank[i]
                        if tk >= gap:
                            tank[i] = tk - gap
                        else:
                            unmet[i] += gap - tk
                            empty[i] += t - bisect_right(
                                a, cum[t0] + tk, t0, t)
                            tank[i] = 0.0
                        stamp[i] = t
                self._fill_junction(j, rates[m][j], need, deficit,
                                    tank, delivered)
        end = self.hours
        for i in range(n):
            t0 = stamp[i]
            if t0 < end:
                gap = cum[end] - cum[t0]
                tk = tank[i]
                if tk < gap:
                    unmet[i] += gap - tk
                    empty[i] += end - bisect_right(
                        a, cum[t0] + tk, t0, end)
        return self._metrics(delivered, unmet, empty, detail)

    def simulate_reference(self, schedule: Schedule, rule: str,
                           detail: bool = False):
        """Naive hour-by-hour simulator (test oracle; same semantics,
        no closed-form draining)."""
        validate_rule(rule)
        schedule.validate(self.scenario.n_zones)
        sc = self.scenario
        n = sc.n_households
        tank = [0.5 * c for c in sc.tank_cap]
        delivered = [0.0] * n
        unmet = [0.0] * n
        empty = [0.0] * n
        mask = schedule.mask_by_hour()
        for t in range(self.hours):
            need = self.need_hour[t % 24]
            m = mask[t % HOURS_PER_WEEK]
            if m:
                self._fill_hour(m, need, rule, tank, delivered)
            for i in range(n):
                use = tank[i] if tank[i] < need else need
                tank[i] -= use
                short = need - use
                unmet[i] += short
                if short > 0.05 * need:
                    empty[i] += 1
        return self._metrics(delivered, unmet, empty, detail)

    def _metrics(self, delivered, unmet, empty, detail):
        sc = self.scenario
        persons = sc.persons_per_household
        weeks = self.weeks
        pop, hh = sc.pop, sc.hh
        lpc = [d / persons / weeks for d in delivered]
        mean = sum(l * p for l, p in zip(lpc, pop)) / self._pop_sum
        un = (sum(u / persons / weeks * p for u, p in zip(unmet, pop))
              / self._pop_sum)
        em = sum(e / weeks * h for e, h in zip(empty, hh)) / self._hh_sum
        order = sorted(range(len(lpc)), key=lpc.__getitem__)
        cump = wsum = worst = 0.0
        limit = 0.10 * self._pop_sum + 1e-9
        for i in order:
            cump += pop[i]
            if cump <= limit:
                worst += lpc[i] * pop[i]
                wsum += pop[i]
            else:
                break
        metrics = Metrics(mean, worst / wsum if wsum else 0.0, un, em)
        if detail:
            return metrics, {
                "litres_per_capita_week": lpc,
                "unmet_per_household": unmet,
                "empty_hours_per_household": empty,
            }
        return metrics
