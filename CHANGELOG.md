# Changelog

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
