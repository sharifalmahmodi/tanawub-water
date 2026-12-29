# Algorithms and provenance

## Provenance table

| Component | Origin | What changed / evidence |
|---|---|---|
| EPANET hydraulics, Wagner pressure-dependent demand | Ready-made (USEPA EPANET via WNTR 1.5.0), used as-is at ingest | Delivery rates cached per active-zone subset so search never re-runs hydraulics |
| Subset-rate cache (all 2^Z active-zone masks) | Adapted: PDD simulation restructured for schedule search | Before/after: own-zone-only fixed rates overstate all-zones-on delivery by 2.6-6.8% per zone; an overlapping rotation designed under fixed rates loses ~5% worst-decile under true subset rates (docs/evaluation.json) |
| Volume-driven tank filling (water-filling shares) | Adapted from volume-driven demand modelling (Hendrickson & Sela 2024 line of work) | Deficit-first weight headroom x (1.5 - fill fraction) vs status-quo capacity weight; same-rotation ablation in evaluation.json |
| Greedy + relocation/swap local search | Ready-made search pattern | Joint across zones under cap/equal-hours/grid constraints; greedy-only ablation reported |
| **TANAWUB** rotation formulation + objective + constraint set | **From scratch** by Sharif Ahmed Mohammed Musaed AL-MAHMODI | This document; ablations: no-deficit (schedule-only), no-local-search, cap 2/4, unequal hours |
| Weighted Gini / decile profile | Ready-made | Equity reporting only |
| Churn-penalised re-optimisation (0.7.0) | Adapted: stability/regularisation penalty pattern (cf. schedule-stability penalties in operations research) applied to announced blocks | Objective minus penalty x changed announced blocks, local search from the announced schedule; measured before/after in docs/stability.json — from-scratch re-optimisation moved 47 announced blocks over four need-drift transitions, penalised re-optimisation moved 9 while retaining 78.5% of the objective gain over holding fixed |

No component is claimed as world-first. The claimed gap, in searched
sources, is the combination: household-level tank heterogeneity +
deficit-first filling + concurrency-capped predictable weekly rotation
+ Arabic operator platform, measured against a strong equal-hours
baseline rather than only a status-quo rotation.

## TANAWUB formulation

Decision: for each zone z, a set of 2-hour blocks on the 6-hour start
grid (28 candidate starts), repeating weekly.

Constraints:
- concurrency: at most K zones active in any hour (headline K=1);
- equal zone-hours: every zone receives the same number of blocks
  (8 zone-hours/week on the benchmark) — a fairness floor, because
  the unconstrained optimum sacrifices a zone to lift the objective
  (measured in the unequal-hours ablation);
- predictability: fixed weekly rotation on clock-friendly starts.

Objective: maximise `worst10 - 0.5 * unmet`, where worst10 is
population-weighted mean delivered L/capita/week over the worst
decile of households and unmet is unmet need L/capita/week, both
from the household tank twin under subset-rate hydraulics and the
chosen filling rule.

Search: joint greedy (repeatedly add the feasible block with the
best simulated objective) then single-block relocation local search plus cross-zone block-swap
local search (under a concurrency cap the improving slot is usually
occupied by another zone, so swaps escape optima relocations
cannot), alternating until neither neighbourhood improves.

## Pseudocode

```
blocks[z] = [] for all zones
repeat total_blocks times:               # greedy
    best = argmax over feasible (z, start) of objective(blocks + block)
    add best block
repeat up to 4 passes:                   # local search
    for each block (z, b):
        move it to the feasible start with best objective, if improving
    stop when a pass makes no move
```

Feasible = no own-zone overlap and concurrency <= K in both hours.

## Complexity

Each objective evaluation is one twin simulation: O(weeks x active
hours x households in active zones) with closed-form draining —
~0.09 s at benchmark size (59 junctions, 2,360 representative
households, 6 weeks). Greedy evaluates O(total_blocks x zones x
starts) candidates; local search O(passes x blocks x starts).
Evaluation counts and runtimes per run are recorded in
docs/evaluation.json. The subset-rate cache is exponential in zones
(2^Z masks) — practical to ~6-8 zones per optimisation district;
larger networks should be split into districts, which is also how
utilities operate rotations.

## Correctness and edge cases

- The fast twin (lazy closed-form draining) is tested against a
  naive hourly reference simulator; they agree to floating-point
  noise, and both reproduce the validated prototype baselines.
- A tank within 1e-6 L of full is treated as full: the status-quo
  weight does not vanish as headroom -> 0, so without the guard a
  floating-point residue flips a full tank into eligibility for a
  whole hour's room. Documented in `twin.py`.
- Empty schedule, single zone, cap = zones, zero-rate junctions and
  uniform tanks are covered by tests / scenarios. With uniform
  tanks the worst decile is already at the mean and TANAWUB's gain
  shows up in unmet need instead — reported, not hidden.
- Local search can strand in a local optimum; no optimality
  guarantee is claimed. Greedy-only and cap-relaxation ablations
  bound the search's contribution.

## Defence explanation (for Sharif to present)

"Intermittent supply is not mainly a volume problem, it is a timing
and storage problem: the same zone-hours can leave the smallest
tanks dry or keep them alive depending on when water arrives and who
captures it. TANAWUB searches over announceable weekly rotations —
2-hour blocks, one zone at a time, equal hours for every zone — and
scores each candidate on a household tank twin fed by real
pressure-dependent hydraulics for every combination of open zones.
The objective is the worst decile, not the average, because equity
is where intermittent supply fails. Where inlet control exists,
deficit-first filling serves the emptiest tanks first; where it does
not, schedule-only mode still improves the worst decile with no new
hardware. On the Net3 benchmark it beats a strong equal-hours,
higher-frequency, deficit-first baseline on worst decile and unmet
need together, across tank scenarios and seeds. It is simulation on
a benchmark network with modelled households — the honest next step
is a utility pilot with measured delivery."

Development was AI-assisted; the algorithm formulation, constraints
and claims are the maintainer's, and every number reproduces from
`scripts/evaluate.py`.
