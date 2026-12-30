# Changelog

## 0.9.0 — 2026-12-30
Resource envelope (small integers amplified into unbounded
allocation), pre-registered before measuring (B1 legacy
weeks=1,000,000 amplification > 1 GB of list pointers plus recorded
live RSS growth; B2 fixed refuses 10/10 grid cases by name < 1 s;
B3 messages < 300 chars; B4 boundary controls accepted; B5 strong
control unchanged). Three boundaries validated sign/type but not
magnitude or order, measured live on unmodified 0.8.0: `weeks` had
no upper bound (payload accepted 53/1,000/1,000,000/10**12; Twin
construction at weeks=20,000 took 0.87 s and raised peak RSS
33 -> 283 MB before simulate(), weeks=1,000,000 needs ~2.7 GB of
prefix-list pointers from a tiny JSON body the rate limit cannot
stop); ingest applied households_per_junction by extending pop/hh
before the length contract (2,000,000 with one tank capacity:
peak RSS 13 -> 59 MB, then refused); zone ids were unbounded
(zone_j=[0,5,000,000] built set(range(5,000,001)) and a
multi-megabyte skipped-zone error in 2.17 s, peak RSS -> 581 MB;
Schedule zone 10,000,000 made a 10,000,001-bit mask). Fix: declared
envelope refused by name before allocating -- MAX_WEEKS=52 (one
year of weekly rotation; reported horizon 6) in validate_payload
and Twin, MAX_ZONES=16 (subset cache needs 2**zones mask rows) in
validate_zone_j/Schedule with bounded messages, ingest length
checks before any list extension so allocation stays proportional
to supplied input. Declared breaking change: weeks > 52, > 16
zones, schedule zone ids >= 16 now refuse (CLI exit 2; API keeps
the recorded-failed-job + HTTP 422 convention, no twin
constructed). Fixed refuses 10/10 in < 1 s; boundary controls
(weeks=52, 16 zones, zone 15, valid ingest) accepted; strong
control byte-identical {mean 356.65, worst10 185.52, unmet 86.26,
empty_h 33.29}. New `scripts/resource_envelope_benchmark.py`,
results `docs/resource-envelope.json`, screenshot 12, 53 tests
(4 new). Residual declared: legitimately large supplied scenarios
still cost proportionally (API body cap 1 MB). Headline metrics
unchanged (declared, not re-run). Still simulation on benchmark
networks, no utility pilot claimed.

## 0.8.0 — 2026-12-30
Equity-gate integrity (corrupted metrics disarmed the gate),
pre-registered before measuring (pass: legacy gate passes >= 6 of
a 12-case corrupted-candidate grid and crashes on >= 1,
zero-baseline verdict not strict-JSON, legacy overflow returns
NaN unmet with a passing gate; fixed code refuses 12/12 by name
at construction and at the gate, overflow refuses, zero-baseline
percentages null + strict JSON with the unmet violation preserved,
controls unchanged). The 0.6.0 gate validated its thresholds but
not the metrics: measured live on unmodified 0.7.0, candidate
worst10 NaN/+inf, unmet NaN/-5, mean +inf/-1 and empty_h -1/999
all passed (8/12; NaN comparisons are all False), worst10 True
was silently read as 1.0, worst10 "185" crashed with an uncaught
TypeError. Reachable without hand-crafting: finite-but-huge
inputs overflow inside the twin (need 1e308 L/capita/day) and
0.7.0 simulate() returned unmet NaN / objective NaN, which the
gate passed against itself. Zero baseline made percentage changes
+inf, so the verdict JSON contained the non-standard token
Infinity. Fix: Metrics validates at construction (finite,
non-negative, empty_h <= 168, bool/string refused by name via
InputContractError), compare_metrics re-validates both objects
(mutated/bypass-constructed metrics refuse), twin overflow
refuses by name, percentage change from a zero baseline is null
(undefined) with violation logic preserved (unmet rising from
zero still fails; worst-decile rising from zero still passes) and
CLI text prints n/a (zero baseline). Fixed refuses 12/12 at both
construction and gate; controls byte-identical (strong baseline
{mean 356.65, worst10 185.52, unmet 86.26, empty_h 33.29}, valid
verdicts/objective unchanged). New
`scripts/gate_integrity_benchmark.py`, results
`docs/gate-integrity.json`, screenshot 11, 49 tests (4 new).
Residual declared: validation bounds metrics to physically
possible values; it does not judge whether finite metrics were
honestly measured. Headline metrics unchanged (declared, not
re-run; bundled control re-simulated only as a byte-identical
check). Still simulation on benchmark networks, no utility pilot
claimed.

## 0.7.0 — 2026-12-29
Stability-aware re-optimisation (schedule churn), pre-registered
before measuring (pass: scratch re-optimisation changes >= 4.0/16
announced blocks per transition on average and beats fixed on mean
objective; stable arm changes <= 50% of scratch's total, retains
>= 50% of scratch's mean-objective gain over fixed, beats fixed).
Need-drift stress sequence 65 -> 72 -> 80 -> 58 -> 50
L/capita/day, hetero1500, cap-1 deficit-first, published rotation
announced week 1: scratch moved 15/8/12/12 of 16 blocks per
transition (47 total, mean 11.75/16; at need 72, 15/16 moved for
objective +1.44 over fixed), fixed mean objective 183.71 vs
scratch 211.81 over transition weeks. Fix: `optimise_stable()`
re-optimises from the announced schedule maximising objective -
churn_penalty * changed_blocks (default penalty 3.0, chosen a
priori), same relocation/swap neighbourhoods; CLI
`optimise --previous-schedule [--churn-penalty]`, API payload
`previous_schedule`/`churn_penalty`, churn reported in the result.
Stable moved 0/2/3/4 blocks (9 total, mean 2.25/16), mean objective
205.78 — 78.5% of scratch's gain over fixed retained; mean
worst-decile 250.54 (fixed 231.14, scratch 256.79), mean unmet
89.52 (fixed 94.86, scratch 89.95). Losses: need 72 retained none
of scratch's small gain, need 58 retained ~29% of that week's
gain. Named refusals: negative/NaN/bool penalty, penalty without
an announced schedule, announced block counts not matching
blocks_per_zone, unequal-hours mode, local_search off. New
`scripts/stability_benchmark.py`, results `docs/stability.json`,
screenshot 10, 45 tests (3 new). Residual declared: penalty is an
operator policy knob; churn counts announced blocks, not measured
household behaviour; need sequence is a stress test. Headline
metrics unchanged (declared, not re-run).

## 0.6.0 — 2026-12-27
CI equity gate (distribution door), pre-registered before measuring.
Legacy measured live on unmodified 0.5.0: `tanawub gate` invalid
choice (exit 2), no action.yml, `simulate` exit 0 for every valid
schedule. Fix: `tanawub gate --baseline-schedule --candidate-schedule
[--scenario] [--rule] [--max-worst-drop-pct 2]
[--max-unmet-increase-pct 2] [--min-worst-decile] [--format
text|json]` simulates both schedules on the same twin, exit 1 naming
violations / 0 pass / 2 refusal by name; composite action.yml;
examples/ci-gate fixtures (improved worst10 +25.45% passes, all-zones-
same-hours worst10 -5.58% and unmet +10.00% fails); CI equity-gate job
runs the shipped action and asserts the regressed fixture fails.
New `scripts/ci_gate_benchmark.py`, results `docs/ci-gate.json`,
screenshot 09, 42 tests (2 new). Residual declared: policy gate over
twin simulation, thresholds are operator choice. Headline metrics
unchanged (declared, not re-run). Not published to the GitHub
Marketplace (listing is the owner's decision).

## 0.5.0 — 2026-12-26
Retry-safe requests (idempotency), pre-registered before measuring.
Measured live on unmodified 0.4.0 with a real threaded server +
SQLite store: same payload + same Idempotency-Key twice created
job_ids 1,2 (2 jobs); same key + different payload silently
accepted as job 3 (HTTP 200); process_one on a done job
re-executed it (audit 3 -> 4, result overwritten); 4 concurrent
same-key POSTs created job_ids 4,5,6,7. Fix: Idempotency-Key
(validated, 1-200 chars of [A-Za-z0-9._:-], else HTTP 400) stored
with canonical payload hash + job_id (schema v2 additive
migration, existing rows preserved); replay returns the original
job_id/result with idempotent_replay=true and no recompute; same
key + different kind/payload is HTTP 409; failed jobs replay the
recorded 422; execution claimed atomically (queued -> running),
done/failed jobs return/re-raise the recorded outcome; no-key
behaviour unchanged; SDK client accepts idempotency_key; OpenAPI
info.version now the real package version (was stale 0.1.0).
Fixed: job_ids [1,1] jobs=1, conflict 409, concurrent [2,2,2,2],
audit unchanged on re-process. New
`scripts/idempotency_benchmark.py`, results
`docs/idempotency.json`, screenshot 08, 40 tests (3 new).
Headline metrics unchanged (declared, not re-run). Still
simulation on benchmark networks, no utility pilot claimed.

## 0.4.0 — 2026-12-25
Simulation input contract, pre-registered before measuring (pass:
legacy silently accepts >= 80% of a corrupted-input grid with >= 10
plausible-but-wrong outputs, >= 3 headline-arm distortions >= 1%,
fixed code refuses 100% with clean controls byte-identical).
44 cases across scenario / rate cache / twin / schedule /
optimiser config / API payload / ingest (hetero1500 strong arm
where metrics compared; legacy 0.3.2 validation/coercion reproduced
in the benchmark script): legacy silently accepted 39/44 (88.6%),
crashed inconsistently on 5, plausible-but-wrong in 31, 10
headline distortions >= 1% (missing zone / NaN-rate zone / phantom
zone: worst10 185.5 -> 0.0, Arabic sheet omits the starved zone;
rule typo `deficit-first`: worst10 -10.0%, unmet +14.0%).
Fix: `InputContractError` named refusals at every boundary —
finite non-negative need/tank/population/households/rates/diurnal,
positive persons/population/households totals, no phantom zones,
duplicate junction ids or scenario/cache zone mismatch, unknown
filling rule and weeks < 1 refused, complete schedules (missing
zone refused, explicit empty zone legal) with canonical keys,
true 2 h blocks and unwrapped integer starts, feasible
equal-hours/block budgets on the 6 h announceable grid, finite
non-negative unmet weight, strict worker payload and scenario-file
keys with no silent coercions, HTTP 400 for non-object /
kind-conflicting API bodies, CLI contract errors exit 2. Fixed
refuses 44/44; clean controls byte-identical (strong 185.52/86.26,
published cap-1 237.94/85.09, headline +28.3% unchanged). New
`scripts/input_contract_benchmark.py`, results
`docs/input-contract.json`, screenshot 07, 37 tests (6 new). Still
simulation on benchmark networks, no utility pilot claimed.

## 0.3.2 — 2026-12-23
Diurnal-pattern misspecification robustness, pre-registered before
running (pass: cap-1 worst-decile above strong equal4 on all five
shape variants, mean gain >= +15%): fixed published hetero1500
rotation under shift +6h/-6h, flat, peaked and inverted diurnal
shapes (same daily total) keeps +27.3..+28.3% worst-decile gain
(mean +27.9% vs +28.3% in-sample), unmet lower than strong on every
variant; schedule-only +2.1..+3.6%. New
`scripts/diurnal_robustness.py`, results
`docs/diurnal-robustness.json`, screenshot 06. Still simulation on
benchmark networks, no utility pilot claimed.

## 0.3.1 — 2026-12-23
Fixed-schedule household-seed transfer, pre-registered before
running (pass: worst-decile above strong baseline on all three
independent household draws, mean gain >= +15%): published
hetero1500 cap-1 rotation applied unchanged to seed7/99/12345
gains +28.0/+30.0/+28.4% worst-decile vs strong equal4 (mean
+28.8% vs +28.3% in-sample), unmet lower on all three seeds;
schedule-only transfer +0.6..+5.5%. New `scripts/seed_transfer.py`,
results `docs/seed-transfer.json`, screenshot 05. Still simulation
on benchmark networks, no utility pilot claimed.

## 0.3.0 — 2026-12-23
Cross-network generalisation: pre-registered Net2 check (identical
protocol to the Net3 headline, no tuning on Net2) — TANAWUB cap-1
worst-decile 186.5 vs strong equal4 deficit 142.98 (+30.4%), unmet
128.03 vs 128.18; schedule-only 141.34 vs status-quo 130.12
(+8.6%); greedy-only 174.66. All-zones-on interaction on Net2 is
20.1-85.2% per zone (vs 2.6-6.8% Net3). New
`scripts/cross_network.py` reproduces it from an ingest scenario;
results in `docs/cross-network.json`. Still simulation on benchmark
networks, no utility pilot claimed.

## 0.2.0 — 2026-12-23
Abundance-regime guard: `optimise_guarded()` re-optimises at the
scenario's measured need and returns the better of the TANAWUB
result and the strong equal4 baseline on the same twin (labelled
`selected`, `baseline_objective` reported); CLI/API optimise uses it
at blocks_per_zone=4. Measured at need 50: worst-decile 312.2 vs
286.4 hetero1500 (+9.0%) and 281.0 vs 262.9 hetero1000 (+6.9%),
unmet lower in both — closing the fixed-schedule abundance loss
documented in 0.1.0 robustness. In-sample twin guarantee only.
31 tests.

## 0.1.0 — 2026-12-22
First release. TANAWUB greedy + local-search rotation optimiser under
concurrency cap, equal zone-hours floor and fixed weekly predictability;
household tank twin (deficit-first and status-quo filling, schedule-only
mode); WNTR/EPANET subset-rate hydraulics cache with bundled Net3
benchmark; equity/predictability/tanker-proxy analytics; SQLite store,
HTTP API, Arabic RTL console and rotation sheet, SDK, CLI, compose
deployment. Evaluation in docs/evaluation.json; fixed-schedule
robustness under perturbed need/tank/rate inputs in
docs/robustness.json (scarcity-regime advantage holds, abundance
regime limit documented). Versioned additive schema migration (v1 indexes, legacy rows kept, newer-schema refusal) with validated atomic backup/restore CLI. API hardening before release: constant-time token comparison, 1 MB request-body cap (413), malformed job-id/Content-Length guards, security headers, escaped console rendering, bounded-drain 413 so oversized clients reliably receive the response instead of a broken pipe (found by suite-order test failure, fixed and re-verified 26/26 three runs in a clean venv). Live OpenAPI 3.1 spec at `/openapi.json` generated beside the handler with a route-drift test. Per-client token-bucket rate limit on the job endpoints (default 60/min, `TANAWUB_RATE_LIMIT_PER_MIN`, 429 + `Retry-After`, health unlimited) and a store-wide lock serialising the shared SQLite connection across server/worker threads, both covered by tests (29 tests). Simulation only:
benchmark network, modelled households, no utility pilot yet.
