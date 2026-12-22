# Changelog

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
