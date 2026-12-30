# CLI reference

```
tanawub scenarios
tanawub baselines --scenario hetero1500
tanawub simulate --scenario hetero1500 --schedule rotation.json \
    --rule deficit_first --arabic-sheet
tanawub optimise --scenario hetero1500 --cap 1 --rule deficit_first \
    --arabic-sheet [--fast] [--json]
tanawub optimise --scenario hetero1500 \
    --previous-schedule announced.json [--churn-penalty 3.0] [--json]
tanawub gate --baseline-schedule old.json \
    --candidate-schedule new.json [--format json]
tanawub serve --db tanawub.db --host 127.0.0.1 --port 8766
```

Common options: `--scenario` (bundled name), `--scenario-file`
(custom JSON, see examples/), `--weeks` (default 6, maximum 52 since 0.9.0 — the resource
envelope refuses larger horizons by name, exit 2; reported
numbers use 6). `--rule status_quo` is the schedule-only, no-new-hardware
mode. `--fast` is greedy-only search. Full optimisation at benchmark
size takes minutes; baselines/simulate take well under a second.

API: `GET /` (Arabic console), `GET /health`, `GET /metrics`,
`GET /api/benchmark`, `GET /api/scenarios`, `GET /api/jobs`,
`GET /api/jobs/<id>`, `POST /api/baselines|simulate|optimise` with a
JSON payload (`scenario`, `cap`, `rule`, `schedule`, ...). Optional
`Authorization: Bearer $TANAWUB_TOKEN`.

Idempotency (0.5.0): POST job endpoints accept an optional
`Idempotency-Key` header (1-200 chars of `[A-Za-z0-9._:-]`).
Same key + same payload replays the original job/result
(`idempotent_replay: true`, no recompute); same key + different
payload/kind is HTTP 409; invalid key is 400. The SDK client
takes `idempotency_key=...`. Without a key, every POST is a new
job, as before. See `docs/idempotency.json`.

Stability-aware re-optimisation (0.7.0): `--previous-schedule`
re-optimises from the announced rotation, moving an announced block
only when the objective gain beats `--churn-penalty` (default 3.0
objective units per moved block); the result reports churn vs the
announced schedule. `--churn-penalty` without
`--previous-schedule` is refused (exit 2), as are a negative/NaN
penalty and an announced schedule whose block counts do not match
`--blocks-per-zone`. The API optimise payload accepts the same pair
as `previous_schedule` / `churn_penalty`. See
`docs/stability.json`.

CI equity gate (0.6.0): `tanawub gate` simulates baseline and
candidate schedules on the same twin and exits 1 naming violations
when worst-decile delivery or unmet need regress beyond the
thresholds (defaults 2% / 2%); refusals exit 2. See
`docs/ci-gate.json`.

Input contract (0.4.0): corrupted/impossible inputs (non-finite or
negative need/tank/rates, missing schedule zones, infeasible
equal-hours requests, typo keys, mistyped values) are refused by
name — CLI exit 2 with a named error, API HTTP 400/422 — instead of
silently producing plausible-but-wrong metrics. See
`docs/input-contract.json`.
