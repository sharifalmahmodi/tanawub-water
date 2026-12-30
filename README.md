# Tanawub — تناوب · intermittent water supply rotation platform

**Same zone-hours, radically fairer water.** 1.0-1.3 billion people
live on intermittent piped supply; in Amman water arrives 1-2 days a
week and households bridge the gap with rooftop tanks and tankers.
Tanawub chooses the weekly zone rotation — and, where inlet control
exists, the household filling rule — so the worst-served households
actually receive water. On the EPANET Net3 benchmark with
heterogeneous modelled tanks, **TANAWUB** (Tank-Aware Network
Allocation With Uncertainty-Bounded rotation, an original algorithm
by Sharif Ahmed Mohammed Musaed AL-MAHMODI) under the strictest
operational constraint, one zone at a time, lifts worst-decile
delivery from **185.5 to 237.9 litres/capita/week (+28.3%)**
against a strong equal-hours, higher-frequency, deficit-first
baseline, with unmet need also lower (85.1 vs 86.3). With
no new hardware at all, the optimised rotation alone
(schedule-only mode) lifts the worst decile from 169.6 to
**192.5**. It is a self-hosted, offline-capable
simulation/operations platform with an Arabic console and rotation
sheet. Simulation on a benchmark network with modelled households —
no utility pilot yet, and none claimed.

![TANAWUB vs baselines, worst-decile delivery](docs/screenshots/01-tanawub-vs-baselines.png)
*PIL rendering of the real evaluation output in
`docs/evaluation.json` (reproduce: `scripts/evaluate.py`).*

## Measured results (Net3 benchmark, 6-week twin, equal 8 zone-hours)

| Scenario | Status-quo equal2 | Strong equal4 deficit | TANAWUB cap-1 deficit | Schedule-only |
|---|---|---|---|---|
| hetero tanks 1500 L | 169.6 / 102.0 | 185.5 / 86.3 | **237.9 / 85.1** | 192.5 / 97.6 |
| uniform tanks 1500 L | 324.9 / 89.0 | 324.9 / 80.8 | **324.9 / 73.3** | 324.9 / 73.3 |
| hetero tanks 1000 L | 166.6 / 117.5 | 182.2 / 92.9 | **240.2 / 95.2** | 205.4 / 100.0 |

Worst-decile / unmet, litres/capita/week at 65 L/capita/day need.
Seed sensitivity, cap-2/cap-4 relaxations, greedy-only and
unequal-hours ablations, equity Gini and deciles:
`docs/benchmarks.md`. Adapted hydraulics before/after: all-zones-on
delivers 2.6-6.8% less per zone than own-zone-only rates, and a
rotation designed under fixed rates loses ~5% of its worst decile
under true subset-rate hydraulics — Tanawub optimises under the true
rates from the start. Robustness (`scripts/robustness.py`,
`docs/robustness.json`): holding the shipped rotation fixed under
perturbed need/tank/rate inputs, it keeps a +20-31% worst-decile
advantage in every scarcity and adverse case, but loses in the
abundance regime (need 50: -15.8% vs the strong baseline) if held
fixed. Since 0.2.0 the optimiser re-optimises at the measured need
and guards the result against the strong baseline on the same twin
(`optimise_guarded`, used by CLI/API): at need 50 the re-optimised
rotation beats the strong baseline 312.2 vs 286.4 worst-decile
(hetero1500, +9.0%; hetero1000 281.0 vs 262.9, +6.9%), with lower
unmet in both. The guard is in-sample on the twin, not an
out-of-sample promise — see `docs/benchmarks.md`.

Cross-network generalisation (0.3.0, pre-registered before the run,
identical protocol, no tuning on the second network): on EPANET
Net2 (32 demand junctions, elevation 18.3-70.1 m vs Net3's
-1.5..20.2 m), TANAWUB cap-1 lifts worst-decile delivery from
142.98 to **186.5 litres/capita/week (+30.4%)** vs the strong
equal4 deficit-first baseline, unmet 128.03 vs 128.18; schedule-only
141.34 vs status-quo 130.12 (+8.6%); greedy-only 174.66, so local
search carries part of the gain on Net2 too. Hydraulic interaction
is far stronger on Net2 (all-zones-on delivers 20.1-85.2% less per
zone than own-zone-only, vs 2.6-6.8% on Net3) — exactly the regime
where subset-rate optimisation should matter most, and it does.
Reproduce: `scripts/ingest_wntr.py` + `scripts/cross_network.py`;
results in `docs/cross-network.json`. Still simulation on benchmark
networks with modelled households — no utility pilot claimed.

Household-seed transfer (0.3.1, pre-registered): the published
hetero1500 cap-1 rotation applied **unchanged** to three independent
household draws keeps +28.0/+30.0/+28.4% worst-decile gain vs the
strong baseline (mean +28.8%, vs +28.3% in-sample), unmet lower on
all three — the gain is not fitted to one household draw.
Schedule-only transfer is weaker (+0.6..+5.5%), printed in
`docs/seed-transfer.json` (reproduce: `scripts/seed_transfer.py`).

![Fixed-schedule seed transfer](docs/screenshots/05-seed-transfer.png)
*PIL rendering of the real transfer output in
`docs/seed-transfer.json`.*

Diurnal-pattern misspecification (0.3.2, pre-registered):
robustness above perturbs need level, tank and rate, not the shape of
the daily demand pattern. Holding the published rotation fixed under
five shape variants with the same daily total (shift +6h/-6h, flat,
peaked, inverted 12h), cap-1 keeps +27.3..+28.3% worst-decile gain
(mean +27.9% vs +28.3% in-sample), unmet lower than the strong
baseline on every variant; schedule-only +2.1..+3.6%. Reproduce:
`scripts/diurnal_robustness.py`; full output
`docs/diurnal-robustness.json`.

![Diurnal-pattern misspecification](docs/screenshots/06-diurnal-robustness.png)
*PIL rendering of the real output in
`docs/diurnal-robustness.json`.*

Input contract (0.4.0, pre-registered before measuring): the inputs
that determine every reported number were barely validated, so
corrupted values silently produced plausible-but-wrong metrics or
silently altered schedules. On a 44-case corrupted-input grid
(scenario / rate cache / twin / schedule / optimiser config / API
payload / ingest; hetero1500 strong arm where metrics are compared,
legacy 0.3.2 behaviour reproduced in the benchmark script), legacy
code silently accepted 39/44 (88.6%), crashed inconsistently on 5,
and produced plausible-but-wrong output in 31; 10 cases distorted a
headline-arm metric by >= 1% — a schedule missing zone 3 (or a
NaN-rate zone, or a phantom zone) collapses worst-decile 185.5 to
0.0 and the Arabic sheet simply omits the starved zone, and a rule
typo (`deficit-first`) silently ran status-quo filling (worst10
-10.0%, unmet +14.0%) while the response echoed the typo. Since
0.4.0 every boundary refuses by name (`InputContractError`; HTTP 400
for non-object / kind-conflicting API bodies, CLI exit 2): finite
non-negative need/tank/population/households/rates, no phantom or
duplicate junction/zone identity, scenario/cache zone agreement,
complete schedules with canonical keys and true 2 h blocks,
feasible equal-hours requests on the 6 h grid, and strict payload /
scenario-file keys with no silent coercions (`bool("false")`,
`int(1.9)`). Fixed code refuses 44/44; clean controls are
byte-identical (headline +28.3% unchanged). Reproduce:
`scripts/input_contract_benchmark.py`; full output
`docs/input-contract.json`. Still simulation on benchmark networks,
no utility pilot claimed.

![Input contract corrupted-input grid](docs/screenshots/07-input-contract.png)
*PIL rendering of the real benchmark output in
`docs/input-contract.json`.*

Retry-safe requests (0.5.0, pre-registered before measuring): the
platform targets low-connectivity operators, yet a client retry
after a dropped connection duplicated the job and the compute —
measured live on 0.4.0, the same payload with the same
`Idempotency-Key` created job_ids 1 and 2, the same key with a
different payload was silently accepted as job 3, 4 concurrent
same-key POSTs created 4 jobs, and re-processing a done job
silently re-executed it and overwrote its result. Since 0.5.0 the
key is stored with a canonical payload hash (schema v2, additive
migration): a replay returns the original job_id/result with
`idempotent_replay: true` and no recompute, the same key with a
different payload/kind is HTTP 409, an invalid key is 400, a
failed job replays its recorded 422, job execution is claimed
atomically (queued -> running) so it runs at most once, and
no-key requests behave exactly as before. The OpenAPI document
also now reports the real package version instead of a stale
0.1.0. Reproduce: `scripts/idempotency_benchmark.py`; full output
`docs/idempotency.json`. Headline metrics unchanged (declared,
not re-run).

![Idempotency benchmark legacy vs fixed](docs/screenshots/08-idempotency.png)
*PIL rendering of the real benchmark output in
`docs/idempotency.json`.*

CI equity gate (0.6.0, pre-registered before measuring): Tanawub had
no integration door — `tanawub gate` was an invalid choice, there was
no GitHub Action, and `simulate` exited 0 for every valid schedule, so
a rotation change that starves the worst decile could merge silently.
Since 0.6.0, `tanawub gate --baseline-schedule --candidate-schedule`
simulates both schedules on the same twin and exits 1 naming each
violation when worst-decile delivery drops more than
`--max-worst-drop-pct` (default 2%) or unmet need rises more than
`--max-unmet-increase-pct` (default 2%), with an optional
`--min-worst-decile` floor; refusals exit 2 by name. A composite
`action.yml` ships the same gate for CI, and this repo's CI runs the
shipped action on a passing fixture and asserts a regressed fixture
(all zones opened at the same hours: worst decile 185.52 -> 175.16,
-5.58%; unmet +10.00%) fails. Fixtures in `examples/ci-gate/`;
reproduce `scripts/ci_gate_benchmark.py`, full output
`docs/ci-gate.json`. It is a policy gate over twin simulation —
thresholds are the operator's choice and passing is not field
evidence. Headline metrics unchanged (declared, not re-run).

![CI equity gate passing and regressed fixtures](docs/screenshots/09-ci-equity-gate.png)
*PIL rendering of the real gate output in `docs/ci-gate.json`.*

Stability-aware re-optimisation (0.7.0, pre-registered before
measuring): predictability is the product, yet the only
re-optimisation path was from scratch — and it rewrites the
announced rotation almost wholesale. On a need-drift stress
sequence (65 → 72 → 80 → 58 → 50 L/capita/day, hetero1500, cap-1,
published rotation announced at week 1), re-optimising from
scratch each week moved 15, 8, 12 and 12 of the 16 announced blocks
(mean 11.75/16 per transition) — at need 72 it moved 15/16 blocks
for an objective gain of only +1.44 over holding the announced
rotation fixed, because the objective surface is flat and the
greedy path is arbitrary among near-optima. Holding fixed instead
forfeits real equity as need drifts (mean objective over the four
transition weeks 183.71 vs scratch 211.81; mean worst-decile 231.14
vs 256.79). Since 0.7.0, `tanawub optimise --previous-schedule
announced.json [--churn-penalty 3.0]` (API payload
`previous_schedule` / `churn_penalty`) re-optimises from the
announced schedule, moving a block only when the gain beats the
penalty in objective units: it moved 0, 2, 3 and 4 blocks (9 total
vs scratch's 47, mean 2.25/16) and retained 78.5% of scratch's
mean-objective gain over fixed (205.78 vs 183.71 fixed / 211.81
scratch; mean worst-decile 250.54, mean unmet 89.52 vs scratch
89.95 and fixed 94.86). Losses printed: at need 72 the stable arm
moved nothing and retained none of scratch's small gain, and at
need 58 it retained only ~29% of that week's gain; its mean
worst-decile stays below scratch's. The penalty is an operator
policy knob (default 3.0, chosen a priori, not tuned on this
sequence), churn counts announced blocks, not measured household
behaviour, and the need sequence is a stress test, not a typical
week. Reproduce: `scripts/stability_benchmark.py`; full output
`docs/stability.json`. Headline metrics unchanged (declared, not
re-run).

![Schedule churn under drifting need](docs/screenshots/10-stability-churn.png)
*PIL rendering of the real benchmark output in
`docs/stability.json`.*

Equity-gate integrity (0.8.0, pre-registered before measuring): the
CI gate validated its thresholds but not the metrics it compares,
and NaN comparisons are all False — so corrupted metrics silently
disarmed it. On a 12-case corrupted-candidate grid against the
strong baseline, the 0.7.0 gate passed 8 (worst10 NaN/+inf, unmet
NaN/-5, mean +inf/-1, empty_h -1/999), silently read `True` as
worst10 1.0, and crashed with an uncaught `TypeError` on a string.
This was reachable without hand-crafting metrics: finite-but-huge
scenario inputs overflow inside the twin (need 1e308
L/capita/day), and 0.7.0 `simulate()` returned unmet NaN and
objective NaN, which the gate passed against itself. A zero
baseline also made percentage changes +inf, so `--format json`
emitted the non-standard JSON token `Infinity` that strict parsers
reject. Since 0.8.0 `Metrics` validates itself at construction
(finite, non-negative, empty hours ≤ 168/week; bool/string refused
by name), `compare_metrics` re-validates both objects so a mutated
one cannot disarm it, twin overflow refuses by name instead of
returning NaN metrics, and a percentage change from a zero baseline
is `null` (undefined) with the logic preserved — unmet rising from
zero still fails, worst-decile rising from zero still passes — so
the verdict is always strict-JSON serialisable. Fixed code refuses
12/12 grid cases by name at both construction and the gate;
controls are unchanged (strong baseline worst10 185.52, valid
verdicts identical). Residual declared: validation bounds metrics
to physically possible values; it does not judge whether finite
metrics were honestly measured. Reproduce:
`scripts/gate_integrity_benchmark.py`; full output
`docs/gate-integrity.json`. Headline metrics unchanged (declared,
not re-run).

![Equity gate corrupted-metrics grid](docs/screenshots/11-gate-integrity.png)
*PIL rendering of the real benchmark output in
`docs/gate-integrity.json`.*

Resource envelope (0.9.0, pre-registered before measuring): three
boundaries validated sign/type but not magnitude, so one small
integer amplified into unbounded allocation. `weeks` (API payload,
CLI `--weeks`, `Twin`) had no upper bound — the twin allocates
per-hour prefix sums, so on 0.8.0 `weeks=20000` raised peak RSS
33 → 283 MB at construction and `weeks=1000000` needs ~2.7 GB of
list pointers from a tiny JSON body, which the rate limit cannot
stop. `households_per_junction` extended pop/hh lists before the
length contract was checked (2,000,000 with one tank capacity
allocated both lists, then refused), and unbounded zone ids built
`set(range(max_zone+1))` plus a multi-megabyte error
(`zone_j=[0,5000000]`: 2.17 s, peak RSS → 581 MB) and
`1 << zone` concurrency masks. Since 0.9.0 a declared envelope
refuses by name before allocating: `MAX_WEEKS = 52` (a full year of
weekly rotation; reported numbers use 6), `MAX_ZONES = 16` (the
subset-rate cache needs 2**zones mask rows), and ingest checks
supplied lengths before extending any list so allocation stays
proportional to input. Declared breaking change: weeks > 52, more
than 16 zones, and schedule zone ids ≥ 16 now refuse (CLI exit 2;
API keeps the recorded-failed-job + HTTP 422 convention, with no
twin constructed). Fixed code refuses 10/10 grid cases by name in
<1 s with bounded messages; boundary controls (weeks=52, 16 zones,
zone 15, valid ingest) and the strong-baseline control
(worst10 185.52) are unchanged. Residual declared: legitimately
large supplied scenarios still cost proportionally (API body cap
1 MB). Reproduce: `scripts/resource_envelope_benchmark.py`; full
output `docs/resource-envelope.json`. Headline metrics unchanged
(declared, not re-run).

![Resource envelope amplification grid](docs/screenshots/12-resource-envelope.png)
*Agent-drawn PIL rendering of the real benchmark output in
`docs/resource-envelope.json`.*

![Cross-network Net2 worst-decile by arm](docs/screenshots/04-cross-network-net2.png)
*PIL rendering of the real Net2 evaluation output in
`docs/cross-network.json` (reproduce: `scripts/cross_network.py`).*

![Worst decile across tank scenarios](docs/screenshots/02-scenarios-worst-decile.png)
![Arabic rotation sheet from a real optimise run](docs/screenshots/03-arabic-rotation-sheet.png)

## Why this exists

Intermittent supply is a timing-and-storage problem as much as a
volume problem. Equal zone-hours look fair on a spreadsheet and are
not: bigger tanks capture more under status-quo filling, weak-pressure
zones refill slowly, and an unannounced rotation cannot be planned
around. Utilities control the rotation even when they cannot control
total volume. Research prototypes optimise valves or village tanks;
Tanawub is the operator platform for the household-level decision:
which zones, which 2-hour windows, one zone at a time, equal hours
for every zone, same rotation every week so it can be announced —
scored on a household tank twin fed by pressure-dependent hydraulics
for every combination of open zones.

## Quick start

```bash
pip install .
tanawub baselines --scenario hetero1500
tanawub optimise --scenario hetero1500 --cap 1 --arabic-sheet
tanawub optimise --scenario hetero1000 --rule status_quo --fast
tanawub serve --port 8766   # Arabic console + API
```

Or `docker compose up`. Pure stdlib Python >= 3.10, no runtime
dependencies, works offline; WNTR/EPANET is ingest-time only
(`scripts/ingest_wntr.py` builds a rate cache for your network).

## System shape

EPANET/WNTR ingest (pressure-dependent subset-rate cache) ->
household tank twin (deficit-first / status-quo filling,
schedule-only mode) -> TANAWUB greedy + relocation/swap local
search under concurrency cap, equal-hours floor and 6-hour
announceable grid -> equity/predictability/tanker-proxy analytics
-> SQLite store with jobs and audit log -> HTTP API + Arabic RTL
console, SDK, CLI, Arabic rotation sheet. Optional Bearer token;
`/health`, `/metrics` and a live OpenAPI 3.1 spec at
`/openapi.json` (kept beside the handler, test-asserted against
the routed paths so it cannot drift); compose deployment. Aggregate data only —
no household identity exists in the schema.

## Algorithms and provenance

Ready-made: EPANET/Wagner pressure-dependent demand (ingest),
greedy + local-search pattern, weighted Gini. Adapted: subset-rate
hydraulics cache (before/after measured above) and volume-driven
tank filling with a deficit-first weight. From scratch: **TANAWUB**
— worst-decile objective under concurrency cap, equal-hours floor
and fixed weekly predictability, jointly with the filling rule.
Full table, complexity, failure modes and a defence explanation:
`docs/algorithms.md`. Prior art and the gap:
`docs/prior-art-and-market.md`. Scorecard vs the previous flagship
and harsh-judge answers: `docs/scorecard-and-harsh-judge.md`.

## Limits, stated plainly

- Net3/Net2 are benchmark networks, not an Arab utility's network; tanks
  and population are modelled, need is a flat 65 L/capita/day.
  A pilot with measured delivery is the next evidence step.
- Deficit-first filling needs controllable inlets; schedule-only
  mode is the no-hardware claim and is reported separately.
- Greedy + local search has no optimality guarantee; ablations
  bound what each component contributes.
- The tanker figure is a labelled proxy, not measured purchases.
- Planning tool only: it does not control valves or SCADA, and a
  rotation needs operator review before announcement.

## Who pays, honestly

Water utilities and municipalities running IWS rotations, and
NGO/development programmes funding urban water equity, already pay
for tanker gaps, complaints and emergency response. Core is MIT and
self-hosted; livelihood path is paid deployment, network/tank
calibration and pilot measurement support. No customers, users,
pilots or revenue are claimed.

Development was AI-assisted; design, algorithm and claims are the
maintainer's, and every number above reproduces from
`scripts/evaluate.py` or a test. 53 tests, CI on Python
3.10-3.12. MIT licence. Cite via CITATION.cff.
