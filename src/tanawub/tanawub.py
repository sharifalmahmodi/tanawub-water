"""TANAWUB -- Tank-Aware Network Allocation With Uncertainty-Bounded
rotation.  Original algorithm by Sharif Ahmed Mohammed Musaed
AL-MAHMODI (development AI-assisted, disclosed in the README).

Problem: choose a fixed weekly rotation of 2-hour supply blocks for
the zones of an intermittent water supply (IWS) network so that the
worst-served households -- small tanks, high elevation, weak
pressure -- actually receive water, under three operational
constraints utilities really face:

1. a concurrency cap (at most K zones open at once; K=1 is the
   strictest and the headline regime),
2. an equal zone-hours floor (no zone may be sacrificed to lift the
   average; the unconstrained optimum does exactly that, which is
   why the constraint exists -- see docs/algorithms.md),
3. predictability: blocks sit on a 6-hour start grid and the same
   rotation repeats weekly, so the schedule can be announced and
   households can plan storage around it.

Objective: maximise worst-decile delivered litres/capita/week minus
lambda x unmet litres/capita/week, evaluated on the household tank
twin under subset-rate hydraulics, jointly with the filling rule
(deficit-first where inlet control exists, status-quo in
schedule-only mode).  Search: joint greedy block placement (each
step adds the feasible block with the best simulated objective)
followed by single-block relocation and cross-zone block-swap local
search to a local optimum in both neighbourhoods.
No optimality guarantee is claimed; the greedy-only ablation and
cap relaxations bound what the search leaves on the table.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from .domain import (BLOCK_HOURS, HOURS_PER_WEEK, InputContractError,
                     OptimiseConfig, Schedule, require_finite_number)
from .twin import Twin

# Default stability price (0.7.0): objective units
# (L/capita/week of worst10 - 0.5*unmet) a moved announced block
# must earn back before re-optimisation may move it.  Chosen a
# priori at ~1.3% of the headline worst decile per moved block;
# measured, not tuned, in docs/stability.json.
DEFAULT_CHURN_PENALTY = 3.0


@dataclass
class OptimiseResult:
    schedule: Schedule
    metrics: object          # domain.Metrics
    config: OptimiseConfig
    evaluations: int
    runtime_seconds: float
    greedy_objective: float | None = None
    selected: str = "tanawub"
    baseline_objective: float | None = None
    churn: dict | None = None
    churn_penalty: float | None = None

    def to_dict(self) -> dict:
        out = {
            "schedule": self.schedule.to_dict(),
            "zone_hours": {str(z): h for z, h in
                           self.schedule.zone_hours().items()},
            "max_concurrency": self.schedule.max_concurrency(),
            "metrics": self.metrics.to_dict(),
            "objective": round(
                self.metrics.objective(self.config.unmet_weight), 2),
            "greedy_objective": (round(self.greedy_objective, 2)
                                 if self.greedy_objective is not None
                                 else None),
            "selected": self.selected,
            "baseline_objective": (
                round(self.baseline_objective, 2)
                if self.baseline_objective is not None else None),
            "config": {
                "cap": self.config.cap,
                "rule": self.config.rule,
                "blocks_per_zone": self.config.blocks_per_zone,
                "local_search": self.config.local_search,
                "unmet_weight": self.config.unmet_weight,
            },
            "evaluations": self.evaluations,
            "runtime_seconds": round(self.runtime_seconds, 2),
        }
        if self.churn is not None:
            out["churn"] = self.churn
            out["churn_penalty"] = self.churn_penalty
        return out


def _feasible(blocks: list[list[int]], zone: int, start: int, cap: int,
              skip: int = -1) -> bool:
    """Can `zone` take a block at `start` without own-zone overlap or
    breaching the concurrency cap?  `skip` ignores one existing block
    of the same zone (relocation)."""
    for h in range(BLOCK_HOURS):
        hour = (start + h) % HOURS_PER_WEEK
        concurrent = 1
        for zz, starts in enumerate(blocks):
            for b, s in enumerate(starts):
                if zz == zone and b == skip:
                    continue
                if hour == s % HOURS_PER_WEEK or \
                        hour == (s + 1) % HOURS_PER_WEEK:
                    if zz == zone:
                        return False
                    concurrent += 1
        if concurrent > cap:
            return False
    return True


def optimise(twin: Twin, config: OptimiseConfig | None = None
             ) -> OptimiseResult:
    """Run TANAWUB greedy + local search on the twin."""
    config = config or OptimiseConfig()
    n_zones = twin.scenario.n_zones
    config.validate(n_zones)
    started = time.perf_counter()
    evaluations = 0

    def objective(blocks: list[list[int]]) -> float:
        nonlocal evaluations
        evaluations += 1
        schedule = Schedule({z: tuple(blocks[z]) for z in range(n_zones)})
        return twin.simulate(schedule, config.rule).objective(
            config.unmet_weight)

    if config.blocks_per_zone is not None:
        ceiling = [config.blocks_per_zone] * n_zones
        total = config.blocks_per_zone * n_zones
    else:
        ceiling = [config.max_blocks_per_zone] * n_zones
        total = 4 * n_zones if config.total_blocks is None \
            else config.total_blocks

    blocks: list[list[int]] = [[] for _ in range(n_zones)]
    # Joint greedy: add one feasible block at a time.
    for _step in range(total):
        best, bz, bs = None, -1, -1
        for z in range(n_zones):
            if len(blocks[z]) >= ceiling[z]:
                continue
            for s in config.starts:
                if not _feasible(blocks, z, s, config.cap):
                    continue
                blocks[z].append(s)
                value = objective(blocks)
                blocks[z].pop()
                if best is None or value > best:
                    best, bz, bs = value, z, s
        if bz < 0:
            break
        blocks[bz].append(bs)
    # config.validate's feasibility checks guarantee greedy can
    # place all `total` blocks, so the equal-hours floor cannot be
    # silently broken by an infeasible request (0.4.0).
    greedy_objective = objective(blocks)
    if config.local_search:
        _local_search(blocks, objective, config, n_zones,
                      greedy_objective)

    schedule = Schedule({z: tuple(blocks[z]) for z in range(n_zones)})
    schedule.validate(n_zones, cap=config.cap)
    metrics = twin.simulate(schedule, config.rule)
    return OptimiseResult(
        schedule=schedule, metrics=metrics, config=config,
        evaluations=evaluations,
        runtime_seconds=time.perf_counter() - started,
        greedy_objective=greedy_objective)


def _local_search(blocks, objective, config, n_zones, current):
    """Relocation + cross-zone swap local search, in place.

    Relocate single blocks while improving, then swap block start
    times between zones (escapes local optima that single
    relocations cannot, because under a concurrency cap the
    improving slot is usually occupied by another zone),
    alternating until neither neighbourhood improves.  ``objective``
    is whatever scalar the caller maximises -- the raw twin
    objective in optimise(), the churn-penalised objective in
    optimise_stable().  Returns the final objective value.
    """
    def relocation_passes(current: float) -> float:
        for _pass in range(config.max_local_passes):
            improved = False
            for z in range(n_zones):
                for b in range(len(blocks[z])):
                    orig = blocks[z][b]
                    best_start, best_value = orig, current
                    for s in config.starts:
                        if s == orig:
                            continue
                        if not _feasible(blocks, z, s, config.cap,
                                         skip=b):
                            continue
                        blocks[z][b] = s
                        value = objective(blocks)
                        if value > best_value + 1e-9:
                            best_value, best_start = value, s
                    blocks[z][b] = best_start
                    if best_start != orig:
                        current = best_value
                        improved = True
            if not improved:
                break
        return current

    def best_swap(current: float):
        best_value, best_pair = current, None
        for z1 in range(n_zones):
            for b1 in range(len(blocks[z1])):
                for z2 in range(z1 + 1, n_zones):
                    for b2 in range(len(blocks[z2])):
                        s1, s2 = blocks[z1][b1], blocks[z2][b2]
                        if s1 == s2:
                            continue
                        blocks[z1][b1], blocks[z2][b2] = s2, s1
                        try:
                            Schedule({z: tuple(blocks[z])
                                      for z in range(n_zones)}).validate(
                                          n_zones, cap=config.cap)
                        except ValueError:
                            blocks[z1][b1], blocks[z2][b2] = s1, s2
                            continue
                        value = objective(blocks)
                        blocks[z1][b1], blocks[z2][b2] = s1, s2
                        if value > best_value + 1e-9:
                            best_value = value
                            best_pair = (z1, b1, z2, b2)
        return best_value, best_pair

    current = relocation_passes(current)
    for _round in range(config.max_local_passes):
        value, pair = best_swap(current)
        if pair is None:
            break
        z1, b1, z2, b2 = pair
        blocks[z1][b1], blocks[z2][b2] = blocks[z2][b2], blocks[z1][b1]
        current = relocation_passes(value)
    return current


def _changed_blocks(previous: Schedule,
                    blocks: list[list[int]]) -> int:
    """Blocks in ``blocks`` that were not announced in ``previous``
    (same zone, same start).  With equal block counts this equals
    the number of announced blocks removed, i.e. half the Hamming
    distance between the two rotations at block level."""
    return sum(1 for z, starts in enumerate(blocks)
               for s in starts if s not in previous.blocks.get(z, ()))


def schedule_churn(previous: Schedule, candidate: Schedule) -> dict:
    """How much of an announced rotation a candidate rewrites.

    The unit households plan around is the announced 2 h block
    (zone, start), so churn counts blocks, not hours: a block moved
    by any amount is one changed announcement.  ``changed_blocks``
    counts candidate blocks absent from ``previous``;
    ``removed_blocks`` the converse (equal when block counts match).
    """
    if not isinstance(previous, Schedule) \
            or not isinstance(candidate, Schedule):
        raise InputContractError(
            "schedule_churn requires Schedule objects, got "
            f"{type(previous).__name__} and "
            f"{type(candidate).__name__}")
    zones = sorted(set(previous.blocks) | set(candidate.blocks))
    per_zone = {}
    changed = removed = total = 0
    for z in zones:
        prev = set(previous.blocks.get(z, ()))
        cand = set(candidate.blocks.get(z, ()))
        per_zone[str(z)] = len(cand - prev)
        changed += len(cand - prev)
        removed += len(prev - cand)
        total += len(cand)
    return {
        "changed_blocks": changed,
        "removed_blocks": removed,
        "total_blocks": total,
        "changed_fraction": round(changed / total, 4) if total else 0.0,
        "per_zone_changed": per_zone,
    }


def optimise_stable(twin: Twin, previous: Schedule,
                    churn_penalty: float = DEFAULT_CHURN_PENALTY,
                    config: OptimiseConfig | None = None
                    ) -> OptimiseResult:
    """Stability-aware re-optimisation (0.7.0).

    The rotation's predictability claim cuts both ways: when need
    changes and the operator re-optimises from scratch, the new
    optimum can flip announced zone days/hours wholesale, and
    households lose the windows they planned storage around; holding
    the announced rotation fixed instead forfeits equity as inputs
    drift (measured in docs/stability.json).  This re-optimises
    starting from the announced schedule, maximising

        twin objective - churn_penalty * changed_blocks

    with the same relocation/swap neighbourhoods as optimise(), so
    an announced block moves only when the move earns back more
    than ``churn_penalty`` objective units.  The result is therefore
    never worse than the announced schedule under the penalised
    objective; its raw objective may sit below a from-scratch
    optimum -- that gap is the measured price of predictability,
    reported via ``churn`` in the result, not hidden.  The 0.2.0
    abundance guard is deliberately not applied here: replacing the
    result with the strong baseline would maximise churn, the exact
    failure this mode exists to avoid.

    Equal-hours only: ``previous`` must already carry
    ``config.blocks_per_zone`` blocks in every zone (changing the
    zone-hours budget is a different announcement decision).
    Off-grid announced starts are preserved if kept; moved blocks
    land on the announceable grid like everywhere else.
    """
    config = config or OptimiseConfig()
    n_zones = twin.scenario.n_zones
    config.validate(n_zones)
    penalty = require_finite_number(churn_penalty, "churn_penalty")
    if penalty < 0:
        raise InputContractError(
            "churn_penalty must be >= 0 (a negative penalty rewards "
            "rewriting the announced rotation)")
    if not isinstance(previous, Schedule):
        raise InputContractError(
            "previous schedule must be a Schedule, got "
            f"{type(previous).__name__}")
    previous.validate(n_zones, cap=config.cap)
    if config.blocks_per_zone is None:
        raise InputContractError(
            "optimise_stable preserves the announced equal-hours "
            "budget and requires blocks_per_zone to be set; use "
            "optimise() for unequal-hours budgets")
    counts = {z: len(previous.blocks[z]) for z in range(n_zones)}
    if set(counts.values()) != {config.blocks_per_zone}:
        raise InputContractError(
            f"previous schedule block counts {counts} do not match "
            f"blocks_per_zone={config.blocks_per_zone}: stability "
            "re-optimisation moves announced blocks, it does not "
            "silently change the zone-hours budget")
    if not config.local_search:
        raise InputContractError(
            "optimise_stable requires local_search=True; with it off "
            "the announced schedule would be returned unchanged "
            "labelled re-optimised")
    started = time.perf_counter()
    evaluations = 0

    def objective(blocks: list[list[int]]) -> float:
        nonlocal evaluations
        evaluations += 1
        schedule = Schedule({z: tuple(blocks[z])
                             for z in range(n_zones)})
        return (twin.simulate(schedule, config.rule).objective(
                    config.unmet_weight)
                - penalty * _changed_blocks(previous, blocks))

    blocks = [list(previous.blocks[z]) for z in range(n_zones)]
    announced_objective = objective(blocks)
    _local_search(blocks, objective, config, n_zones,
                  announced_objective)
    schedule = Schedule({z: tuple(blocks[z]) for z in range(n_zones)})
    schedule.validate(n_zones, cap=config.cap)
    metrics = twin.simulate(schedule, config.rule)
    return OptimiseResult(
        schedule=schedule, metrics=metrics, config=config,
        evaluations=evaluations,
        runtime_seconds=time.perf_counter() - started,
        selected="tanawub_stable",
        churn=schedule_churn(previous, schedule),
        churn_penalty=penalty)


# -- Baselines -------------------------------------------------------
def baseline_equal2(n_zones: int = 4) -> Schedule:
    """Status-quo rotation: two 4-hour sessions per zone per week
    (8 zone-hours), fixed pattern, status-quo filling."""
    return Schedule({
        z: ((z * 24 + 6) % HOURS_PER_WEEK, (z * 24 + 8) % HOURS_PER_WEEK,
            (z * 24 + 90) % HOURS_PER_WEEK,
            (z * 24 + 92) % HOURS_PER_WEEK)
        for z in range(n_zones)})


def baseline_equal4(n_zones: int = 4) -> Schedule:
    """Strong baseline: four 2-hour sessions per zone per week (same
    8 zone-hours, higher frequency) with deficit-first filling.
    Frequency alone is a known lever, so TANAWUB must beat this, not
    only the status quo."""
    return Schedule({
        z: tuple((z * 24 + s * 42 + 6) % HOURS_PER_WEEK for s in range(4))
        for z in range(n_zones)})


def optimise_guarded(twin: Twin,
                     config: OptimiseConfig | None = None
                     ) -> OptimiseResult:
    """TANAWUB with an abundance-regime guard.

    Robustness testing (docs/robustness.json) showed the rotation
    optimised for scarcity (need 65) loses to the strong equal4
    baseline when held fixed in abundance (need 50: -15.8%/-13.1%
    worst-decile).  Re-optimising at the measured need is the first
    defence; this guard is the second: the TANAWUB result and the
    strong baseline (same zone-hours, same filling rule) are both
    simulated on the same twin and the better objective is returned,
    labelled in ``selected``.  The guarantee is in-sample on the
    twin only -- it removes a known modelled failure mode, it is
    not an out-of-sample promise about a real network.
    """
    config = config or OptimiseConfig()
    if config.blocks_per_zone != 4:
        raise InputContractError(
            "optimise_guarded compares against the equal4 baseline "
            "and requires blocks_per_zone=4; use optimise() for "
            "other zone-hours budgets")
    result = optimise(twin, config)
    baseline_schedule = baseline_equal4(twin.scenario.n_zones)
    baseline_schedule.validate(twin.scenario.n_zones, cap=config.cap)
    baseline_metrics = twin.simulate(baseline_schedule, config.rule)
    result.baseline_objective = baseline_metrics.objective(
        config.unmet_weight)
    result.evaluations += 1
    if result.baseline_objective > result.metrics.objective(
            config.unmet_weight):
        result.schedule = baseline_schedule
        result.metrics = baseline_metrics
        result.selected = "strong_equal4"
    return result
