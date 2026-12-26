# CLI reference

```
tanawub scenarios
tanawub baselines --scenario hetero1500
tanawub simulate --scenario hetero1500 --schedule rotation.json \
    --rule deficit_first --arabic-sheet
tanawub optimise --scenario hetero1500 --cap 1 --rule deficit_first \
    --arabic-sheet [--fast] [--json]
tanawub serve --db tanawub.db --host 127.0.0.1 --port 8766
```

Common options: `--scenario` (bundled name), `--scenario-file`
(custom JSON, see examples/), `--weeks` (default 6; reported numbers
use 6). `--rule status_quo` is the schedule-only, no-new-hardware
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

Input contract (0.4.0): corrupted/impossible inputs (non-finite or
negative need/tank/rates, missing schedule zones, infeasible
equal-hours requests, typo keys, mistyped values) are refused by
name — CLI exit 2 with a named error, API HTTP 400/422 — instead of
silently producing plausible-but-wrong metrics. See
`docs/input-contract.json`.
