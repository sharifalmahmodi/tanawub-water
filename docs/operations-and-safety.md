# Operations and safety

## Deployment
`docker compose up` (API + Arabic console on :8766, SQLite on a named
volume) or `pip install . && tanawub serve`. Set `TANAWUB_TOKEN`
before exposing beyond localhost; without it the API is open by
design for local/offline use. Works fully offline once installed —
the benchmark data is bundled.

## Runbooks
- **Health**: `GET /health`; job counts at `GET /metrics`; API contract at `GET /openapi.json` (OpenAPI 3.1, test-asserted against the routed paths).
- **A rotation job failed**: the job row stores the error; check
  `GET /api/jobs/<id>`, fix the payload (unknown scenario, invalid
  schedule, cap outside 1..zones are the common causes), resubmit.
  Jobs are idempotent reads of scenario data; resubmitting is safe.
- **Resource envelope (0.9.0)**: `weeks` is capped at 52 and
  zones at 16, refused by name before allocation (a small integer
  previously amplified into unbounded prefix-sum/range/mask
  allocation); scenario ingest checks lengths before extending
  lists. Legitimately large supplied scenarios still cost
  proportionally.
- **Optimisation too slow**: use `--fast` (greedy only) for
  exploration, full search for the announced rotation; reduce
  `--weeks` only for smoke tests, never for reported numbers.
- **Backup / restore**: `tanawub backup --db tanawub.db --out
  backup.db` (consistent online backup); `tanawub restore --from
  backup.db --db tanawub.db --force` validates integrity, required
  tables and schema version first and swaps atomically — an invalid
  backup never touches the live file, and restore refuses to
  overwrite without `--force`.
- **Rollback**: redeploy the previous image/tag; schema migrations
  are additive and versioned (`PRAGMA user_version`, currently v1:
  indexes only), legacy databases migrate in place with rows kept,
  and a database from a newer schema is refused rather than
  silently downgraded. Back up before upgrading.
- **New network**: build a subset-rate cache with
  `scripts/ingest_wntr.py`, validate zones/population/tanks against
  utility records, run baselines first, and compare against the
  utility's current rotation before announcing anything.

## Threat model
- Unauthenticated CPU exhaustion via optimisation endpoints:
  mitigate with `TANAWUB_TOKEN`; job endpoints also carry a
  per-client token-bucket rate limit (default 60/min, set
  `TANAWUB_RATE_LIMIT_PER_MIN`, 0 disables for trusted loopback;
  excess gets 429 + `Retry-After`, `/health` is never limited).
  A reverse-proxy limit can still be layered on top; the console
  itself is read-only.
- Malicious scenario JSON: parsed as data only, validated (lengths,
  positive tanks, zone ranges); no code execution paths.
- Data sensitivity: aggregate only; still treat utility network
  files as operationally sensitive and keep them on-premise.
- Output misuse: a simulated rotation is a planning artefact. It
  must be reviewed by the operator against source capacity, water
  quality, and maintenance constraints before announcement. The
  Arabic sheet carries the simulation disclaimer for this reason.

## Safety limits
Tanawub does not control valves, pumps or SCADA; it produces a
schedule for humans to approve. It makes no water-quality claim.
Benchmark results are simulation on a benchmark network with
modelled households — a pilot on a real network, with measured
delivery, is required before operational claims.
