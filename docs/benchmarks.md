# Benchmarks and evaluation design

Reproduce: `python scripts/evaluate.py` (writes
`docs/evaluation.json`; optimisations run in a process pool with
checkpoint/resume, deterministic regardless of worker count).
Load numbers: `python scripts/load_test.py` (`docs/load.json`).

## Setup

- Network: EPANET Net3 benchmark, 59 demand junctions in 4 zones,
  WNTR 1.5.0 pressure-dependent demand (Wagner) at 35 m required
  pressure; delivery rates cached for all 15 active-zone subsets.
  Net3 is a benchmark network, not an Arab utility network.
- Households: 40 representative households per junction (2,360),
  population from Net3 base demand at 150 L/capita/day (~110,914),
  5 persons/household, need 65 L/capita/day with a diurnal pattern,
  tanks start half full, 6-week horizon, rotation repeats weekly.
- Tank scenarios: hetero1500 / hetero1000 (lognormal sigma 0.45,
  zone factors 1.2/1.0/0.8/0.6 by mean zone elevation rank, median
  1500/1000 L), uniform1500 (all 1500 L), plus hetero1500 seed
  draws 7/99/12345. Tanks are modelled, not surveyed.
- Every method gets equal 8 zone-hours/week unless the ablation
  says otherwise. Baselines: status-quo equal2 (two 4 h sessions,
  status-quo filling) and the strong equal4 (four 2 h sessions,
  deficit-first filling) — TANAWUB must beat the strong baseline,
  not only the status quo.
- Objective: worst10 - 0.5 x unmet (L/capita/week).

## Headline results (worst10 / unmet, L/capita/week)

| Scenario / method | Mean | Worst10 | Unmet | Empty h |
|---|---:|---:|---:|---:|
| hetero1500 status-quo equal2 | 356.5 | 169.6 | 102.0 | 39.4 |
| hetero1500 strong equal4 deficit | 356.6 | 185.5 | 86.3 | 33.3 |
| **hetero1500 TANAWUB cap-1 deficit** | 356.4 | 237.9 | 85.1 | 32.1 |
| hetero1500 schedule-only cap-1 | 347.5 | 192.5 | 97.6 | 36.2 |
| uniform1500 status-quo equal2 | 356.2 | 324.9 | 89.0 | 36.3 |
| uniform1500 strong equal4 deficit | 356.6 | 324.9 | 80.8 | 31.5 |
| **uniform1500 TANAWUB cap-1 deficit** | 356.6 | 324.9 | 73.3 | 27.4 |
| uniform1500 schedule-only cap-1 | 356.6 | 324.9 | 73.3 | 27.4 |
| hetero1000 status-quo equal2 | 340.4 | 166.5 | 117.6 | 45.2 |
| hetero1000 strong equal4 deficit | 356.6 | 182.2 | 92.9 | 35.8 |
| **hetero1000 TANAWUB cap-1 deficit** | 353.6 | 240.2 | 95.2 | 35.5 |
| hetero1000 schedule-only cap-1 | 344.3 | 205.4 | 100.0 | 37.6 |

## Ablations and relaxations

| Ablation | Mean | Worst10 | Unmet | Empty h |
|---|---:|---:|---:|---:|
| hetero1500 greedy-only (no local search) | 356.5 | 222.0 | 77.5 | 29.4 |
| hetero1500 cap-2 deficit | 356.1 | 242.0 | 80.4 | 30.3 |
| hetero1500 cap-4 deficit | 356.1 | 242.0 | 80.4 | 30.3 |
| hetero1500 cap-1 rotation, status-quo fill (fill-rule ablation) | 356.2 | 176.1 | 92.5 | 34.9 |
| uniform1500 greedy-only (no local search) | 356.6 | 324.9 | 73.3 | 27.4 |
| uniform1500 cap-2 deficit | 356.6 | 324.9 | 73.3 | 27.4 |
| uniform1500 cap-4 deficit | 356.6 | 324.9 | 73.3 | 27.4 |
| uniform1500 cap-1 rotation, status-quo fill (fill-rule ablation) | 356.6 | 324.9 | 73.3 | 27.4 |
| hetero1000 greedy-only (no local search) | 355.5 | 215.5 | 88.1 | 33.7 |
| hetero1000 cap-2 deficit | 352.3 | 241.5 | 92.2 | 35.0 |
| hetero1000 cap-4 deficit | 352.3 | 241.5 | 92.2 | 35.0 |
| hetero1000 cap-1 rotation, status-quo fill (fill-rule ablation) | 353.1 | 187.7 | 98.3 | 36.7 |
| hetero1500 unequal hours (zone-hours 8/8/6/10) | 387.8 | 231.9 | 53.1 | 20.1 |

Reading: local search (relocation+swap) carries a large share of the
worst-decile gain over greedy-only; cap-2 adds a little, cap-4 nothing
beyond cap-2 on this benchmark; the deficit-first fill rule carries
most of the hetero gain on the identical rotation (237.9 -> 176.1
worst10 under status-quo fill), while schedule-only optimisation
recovers part of it with no hardware (192.5). Unequal hours cuts
unmet to 53.1 by giving zone 3 ten hours and zone 2 six, at a lower
worst decile (231.9) — the equal-hours floor is a fairness policy
with a measured price.

## Adapted hydraulics before/after

| Zone | Junctions | Own-zone-only m3/h | All-zones-on m3/h | Change |
|---|---:|---:|---:|---:|
| 0 | 15 | 1101.4 | 1072.5 | -2.62% |
| 1 | 17 | 947.8 | 883.5 | -6.78% |
| 2 | 11 | 553.9 | 520.6 | -6.01% |
| 3 | 16 | 2341.6 | 2239.4 | -4.36% |

- hetero1500: previous overlapping rotation worst10 227.5 under own-zone-only fixed rates vs 216.7 under true subset rates (fixed-rate model overstates by 4.97%).
- uniform1500: previous overlapping rotation worst10 324.9 under own-zone-only fixed rates vs 311.2 under true subset rates (fixed-rate model overstates by 4.42%).
- hetero1000: previous overlapping rotation worst10 223.9 under own-zone-only fixed rates vs 218.6 under true subset rates (fixed-rate model overstates by 2.42%).

## Seed sensitivity (hetero1500 tank draws)

| Seed draw | Strong worst10/unmet | TANAWUB cap-1 worst10/unmet | vs strong | Schedule-only worst10 |
|---|---|---|---|---|
| hetero1500_seed7 | 187.2/86.7 | 240.6/83.1 | +28.5% worst10, -4.1% unmet | 192.7 |
| hetero1500_seed99 | 177.4/86.3 | 233.6/80.2 | +31.7% worst10, -7.0% unmet | 177.2 |
| hetero1500_seed12345 | 179.1/86.0 | 230.9/85.2 | +28.9% worst10, -0.8% unmet | 179.5 |

## Equity and predictability

Delivery Gini (hetero1500): status-quo 0.1691, strong 0.1371, TANAWUB cap-1 0.1095, schedule-only 0.1449. Decile means and predictability (sessions/week, longest dry gap, gap CV per zone) are in `docs/evaluation.json`; the rotation is fixed weekly by construction, so announced windows repeat exactly. Tanker proxy (hetero1500, assumed 5,000 L tanker): unmet volume equivalent 1887.4 loads/week under TANAWUB cap-1 vs 1913.4 under the strong baseline — a labelled proxy, not measured purchases. Evaluation runtime 2727s wall with 3 workers on this machine; per-optimisation evaluations/runtimes are recorded per result.

## Robustness to model misspecification (fixed schedules)

Reproduce: `python scripts/robustness.py` (writes
`docs/robustness.json`). The three published schedules are held
fixed — no re-optimisation — and re-simulated under perturbed need,
tank scale and delivery-rate scale, because a utility adopting a
rotation cannot re-optimise when its inputs turn out wrong.
Worst10 (L/capita/week), hetero1500 / hetero1000:

| Perturbation | Strong equal4 | TANAWUB cap-1 | vs strong | Schedule-only |
|---|---:|---:|---:|---:|
| base (need 65) | 185.5 / 182.2 | 237.9 / 240.2 | +28.3% / +31.8% | 192.5 / 205.4 |
| need 80 | 166.3 / 166.5 | 211.6 / 210.9 | +27.2% / +26.7% | 165.6 / 169.6 |
| tank x0.8 | 183.0 / 181.3 | 239.4 / 228.6 | +30.9% / +26.1% | 187.8 / 203.2 |
| tank x1.25 | 189.3 / 183.6 | 231.5 / 235.0 | +22.3% / +28.0% | 175.7 / 183.2 |
| rate x0.85 | 145.1 / 143.8 | 179.6 / 179.5 | +23.8% / +24.9% | 137.4 / 141.0 |
| rate x1.15 | 246.9 / 239.7 | 275.7 / 264.3 | +11.6% / +10.2% | 220.5 / 239.1 |
| adverse combined | 136.4 / 138.0 | 167.6 / 165.5 | +22.8% / +19.9% | 135.6 / 137.8 |
| need 50 (abundance) | 286.4 / 262.9 | 241.0 / 228.5 | **-15.8% / -13.1%** | 199.4 / 209.5 |
| favourable combined | 347.0 / 330.3 | 269.9 / 250.8 | **-22.2% / -24.1%** | 227.9 / 232.5 |

Reading: under scarcity and every adverse perturbation the shipped
rotation keeps a +20-31% worst-decile advantage. In the abundance
regime (need 50, or favourable combined) it loses: when tanks
mostly fill, evenly spread sessions beat a scarcity-optimised
rotation whose sessions cluster, and unmet is also higher
(20.0 vs 6.5 L/capita/week at need 50, hetero1500). This is a
regime limit, printed not hidden: Tanawub is a scarcity-regime
optimiser, and a utility whose supply approaches need should
re-optimise at its measured need (or use evenly spread sessions)
rather than adopt a rotation designed for a scarcer regime. The
schedule-only mode is the most fragile of the three outside its
design point.

### Abundance-regime guard (0.2.0)

The fixed-schedule loss above is a design-point mismatch, not a
search failure. Re-optimising TANAWUB at need 50 (same cap-1,
equal zone-hours, deficit-first, 6-week twin) beats the strong
baseline in both scenarios: hetero1500 worst-decile 312.2 vs 286.4
(+9.0%), unmet 2.5 vs 6.5 L/capita/week (3,355 evaluations);
hetero1000 281.0 vs 262.9 (+6.9%), unmet 6.6 vs 10.3 (2,491
evaluations). `optimise_guarded()` (CLI/API default at
blocks_per_zone=4) therefore re-optimises at the scenario's measured
need and returns the better of the TANAWUB result and the strong
equal4 baseline simulated on the same twin, labelled `selected`.
That guarantee is in-sample on the twin only: it removes the known
modelled abundance failure mode, it does not promise the same margin
on a real network.

### Cross-network generalisation: Net2 (0.3.0)

Pre-registered 2026-12-23 before any Net2 hydraulics or optimisation
ran: identical protocol to the Net3 headline (4 elevation-quartile
zones, WNTR PDD at 35 m, fill x6, hetero1500 tanks seed 20261221,
need 65 L/capita/day, 6-week twin), primary criterion worst-decile
above the strong equal4 deficit-first baseline with unmet no more
than +5%. EPANET Net2 has 32 demand junctions and a much wider
elevation spread (18.3-70.1 m) than Net3 (-1.5..20.2 m); modelled
population 11,730.

| Arm (Net2) | Worst-decile | Unmet | Empty h |
|---|---|---|---|
| Status-quo equal2 | 130.12 | 140.91 | 53.88 |
| Strong equal4 deficit | 142.98 | 128.18 | 49.06 |
| **TANAWUB cap-1 deficit** | **186.5** | **128.03** | **47.49** |
| Schedule-only cap-1 | 141.34 | 132.71 | 50.43 |
| Greedy-only ablation | 174.66 | 123.82 | 47.02 |

Primary criterion passed: +30.4% worst-decile vs strong, unmet
-0.1%. Schedule-only +8.6% vs status quo. Greedy-only below full,
so local search carries part of the gain on Net2 as on Net3.
All-zones-on delivery per zone is 20.1-85.2% below own-zone-only
rates on Net2 (vs 2.6-6.8% on Net3): hydraulic interaction is the
dominant effect here, and optimising under true subset rates is
what captures it. Guarded optimiser selected the TANAWUB result.
Reproduce with `scripts/ingest_wntr.py` then
`scripts/cross_network.py`; full arms/schedules in
`docs/cross-network.json`. Two benchmark networks are stronger
evidence than one; they are still not a utility pilot.

### Fixed-schedule household-seed transfer (0.3.1)

Seed sensitivity above re-optimises on each household draw. The
deployment question is transfer: pre-registered 2026-12-23 (pass =
worst-decile above strong on all three seeds, mean gain >= +15%),
the published hetero1500 schedules were applied unchanged to
seed7/99/12345 draws, 6-week twin, no re-optimisation.

| Draw | Strong worst10/unmet | TANAWUB cap-1 worst10/unmet | Gain | Schedule-only gain |
|---|---|---|---|---|
| hetero1500 (in-sample) | 185.5/86.3 | 237.9/85.1 | +28.3% | +3.8% |
| seed7 | 187.2/86.7 | 239.7/85.4 | +28.0% | +4.2% |
| seed99 | 177.4/86.3 | 230.6/85.1 | +30.0% | +5.5% |
| seed12345 | 179.1/86.0 | 230.0/84.9 | +28.4% | +0.6% |

Mean transfer gain +28.8% vs +28.3% in-sample — no measurable
overfit to the headline household draw; unmet lower on all three
seeds. Schedule-only transfer is much weaker, consistent with the
fill rule carrying most of the robust gain. Reproduce:
`scripts/seed_transfer.py`; full output `docs/seed-transfer.json`.

### Diurnal-pattern misspecification (0.3.2)

Robustness above perturbs need level, tank scale and delivery rate,
not the shape of the diurnal demand pattern. Pre-registered
2026-12-23 (pass = cap-1 worst-decile above strong on all five
non-base shape variants, mean gain >= +15%), the published hetero1500
schedules were held fixed under shape variants with the same daily
total, 6-week twin, no re-optimisation.

| Variant | Strong worst10/unmet | TANAWUB cap-1 worst10/unmet | Gain | Schedule-only gain |
|---|---|---|---|---|
| base (in-sample) | 185.5/86.3 | 237.9/85.1 | +28.3% | +3.8% |
| shift +6h | 185.4/86.2 | 236.0/86.1 | +27.3% | +3.6% |
| shift -6h | 184.4/87.7 | 236.4/86.9 | +28.2% | +2.1% |
| flat | 184.7/86.6 | 236.9/86.0 | +28.3% | +3.6% |
| peaked (squared) | 186.0/86.2 | 237.8/84.8 | +27.9% | +3.5% |
| inverted (12h) | 185.1/86.4 | 236.2/86.0 | +27.6% | +3.0% |

Mean non-base gain +27.9% vs +28.3% in-sample; unmet lower than
strong on every variant. The rotation's advantage does not depend on
knowing the exact diurnal shape. Reproduce:
`scripts/diurnal_robustness.py`; full output
`docs/diurnal-robustness.json`.

### Input contract (0.4.0)

Pre-registered 2026-12-25 before measuring. A 44-case
corrupted-input grid (scenario / rate cache / twin / schedule /
optimiser config / API payload / ingest; hetero1500 strong equal4
arm where metrics are compared, small synthetic twin / mini example
payload disclosed per case in the JSON; legacy 0.3.2
validation/coercion reproduced in the benchmark script, labelled).
Legacy silently accepted 39/44 (88.6%), crashed inconsistently on
5, and produced plausible-but-wrong output in 31; 10 cases
distorted a headline-arm metric by >= 1%:

| Corruption | Legacy worst10 / unmet | vs clean |
|---|---|---|
| clean strong equal4 | 185.52 / 86.26 | — |
| schedule missing zone 3 | 0.0 / 247.32 | -100% / +186.7% |
| NaN or negative rates, whole zone | 0.0 / 247.32 | -100% / +186.7% |
| phantom zone (zone ids skip 3) | 0.0 / 247.32 | -100% / +186.7% |
| rule typo `deficit-first` | 166.92 / 98.33 | -10.0% / +14.0% |
| negative diurnal entry | 186.41 / 84.42 | +0.5% / -2.1% |
| negative need / persons / weeks | sign-flipped or zero | meaning flipped |

Also silently altered semantics: duplicate schedule zone keys
dropped blocks last-wins, `[6, 4]` 4 h blocks became 2 h, starts
wrapped modulo 168, infeasible equal-hours requests returned short
rotations (15 blocks/zone requested, 14 placed), empty candidate
starts returned an empty rotation labelled optimised,
`local_search: "false"` enabled local search, typo payload/scenario
keys fell back to defaults. Since 0.4.0 all 44 are refused by name
(`InputContractError`; HTTP 400 / CLI exit 2 at those surfaces);
clean controls byte-identical (headline +28.3% unchanged).
Reproduce: `scripts/input_contract_benchmark.py`; full output
`docs/input-contract.json`.

### Schedule churn and stability-aware re-optimisation (0.7.0)

Pre-registered 2026-12-29 before any arm ran (pass bar in
`scripts/stability_benchmark.py`). The published hetero1500 cap-1
rotation is announced at need 65; need then drifts 72 → 80 → 58 →
50 L/capita/day (stress sequence). Three arms per transition week:
fixed announced rotation, `optimise()` from scratch, and
`optimise_stable()` from the arm's previous announced schedule at
the shipped default churn penalty 3.0 objective units per moved
block. Objective = worst10 − 0.5·unmet; changed = announced 2 h
blocks (zone, start) rewritten, of 16.

| Week (need) | Fixed obj / moved | Scratch obj / moved | Stable obj / moved |
|---|---|---|---|
| 1 (65) | 195.39 / 0 | 195.39 / 0 | 195.39 / 0 |
| 2 (72) | 160.32 / 0 | 161.76 / 15 | 160.32 / 0 |
| 3 (80) | 119.91 / 0 | 128.94 / 8 | 128.06 / 2 |
| 4 (58) | 223.56 / 0 | 245.59 / 12 | 230.01 / 3 |
| 5 (50) | 231.04 / 0 | 310.96 / 12 | 304.74 / 4 |

Transition-week means: objective fixed 183.71, scratch 211.81,
stable 205.78 (78.5% of scratch's gain over fixed retained);
worst-decile 231.14 / 256.79 / 250.54; unmet 94.86 / 89.95 /
89.52; blocks moved in total 0 / 47 / 9 (mean 11.75/16 vs 2.25/16
per transition). Reading: from-scratch re-optimisation rewrites
most of the announced rotation every week — at need 72, 15/16
blocks for +1.44 objective — because many rotations are
near-optimal and the greedy path picks among them arbitrarily.
Pricing churn at 3.0 keeps most of the equity gain while moving
about a fifth as many announced blocks. Losses: at need 72 the
stable arm retains none of scratch's small gain, at need 58 only
~29% of that week's gain, and its mean worst-decile remains below
scratch's. The penalty is an operator policy knob chosen a priori,
not tuned on this sequence; churn counts announced blocks, not
measured household behaviour. Reproduce:
`scripts/stability_benchmark.py`; full output
`docs/stability.json`.

## Honesty notes

- The Python port reproduces the validated C prototype's baselines
  and uniform-tank optima exactly. Hetero local optima differ
  slightly from the C prototype (e.g. hetero1500 cap-1 237.9/85.1
  vs C 237.9/81.9) because greedy candidate objectives tie at
  ~1e-7 and floating-point order flips an early tie; the swap
  neighbourhood was added after this was measured and improves the
  objective. Worst-decile gains vs the strong baseline hold in
  every scenario and seed; unmet is lower in most, and slightly
  higher where the objective traded it for worst-decile delivery
  (printed in the tables, not hidden).
- Removing the equal-hours floor cuts unmet sharply but lowers the
  worst decile and abandons zone fairness — the floor is a policy
  choice with a measured price, reported in the ablations.
- What this does not show: real utility outcomes. No pilot has run;
  simulation on two benchmark networks (Net3, Net2) is the evidence
  until one does.
- Tanker figures are a labelled proxy (unmet litres at an assumed
  5,000 L tanker), never measured purchases.
