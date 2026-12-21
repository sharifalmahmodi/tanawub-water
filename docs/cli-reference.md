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
