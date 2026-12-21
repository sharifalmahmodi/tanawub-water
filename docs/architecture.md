# Architecture

Tanawub is a self-hosted simulation/operations platform. Pure
stdlib Python >= 3.10 at runtime; WNTR/EPANET is an ingest-time tool
only.

```
EPANET network (.inp)
  |  scripts/ingest_wntr.py (WNTR PDD, all active-zone subsets)
  v
Subset-rate cache  ---->  hydraulics.RateCache
Household scenario ---->  domain.Scenario (tanks, population, zones)
                              |
                              v
                        twin.Twin (6-week hourly household tank twin,
                        closed-form draining, deficit-first /
                        status-quo water-filling)
                              |
                              v
                        tanawub.optimise (TANAWUB greedy + local
                        search; cap, equal-hours floor, 6 h grid)
                              |
              +---------------+---------------+
              v               v               v
        analytics        report          worker (job queue)
        (Gini, deciles,  (Arabic sheet,       |
         predictability,  English summary)    v
         tanker proxy)                  store (SQLite: scenarios,
              |                          jobs, audit log)
              +---------------+---------------+
                              v
                    server (HTTP API + Arabic RTL console)
                    client (SDK) · cli (tanawub command)
```

Layers and contracts:

- **domain** — `Schedule` (fixed weekly rotation of 2 h blocks),
  `Scenario`, `Metrics`, `OptimiseConfig`; validation of overlap,
  concurrency cap, zone ranges.
- **hydraulics** — subset-rate cache; bundled Net3 benchmark;
  own-zone-only comparator cache for before/after measurement.
- **twin** — exact hourly semantics with lazy closed-form draining;
  a naive reference simulator is kept as a test oracle.
- **tanawub** — TANAWUB search + the two baselines every claim is
  measured against.
- **analytics / report** — equity (weighted Gini, decile profile),
  predictability (sessions, dry gaps), tanker-avoidance *proxy*,
  Arabic rotation sheet.
- **store / worker / server / client / cli** — SQLite persistence
  with audit log, queued simulate/optimise/baselines jobs, HTTP API
  with optional Bearer token, Arabic RTL read-only console, SDK,
  CLI. Docker compose deployment with a named volume; rollback is
  redeploying the previous image/tag — state is one SQLite file.

Data boundaries: aggregate planning data only. No household identity,
no personal data, no secrets in scenario files. Optimisation is
CPU-bound by design (minutes at benchmark size) and runs as a job so
every result is stored with its payload and reproducible.
