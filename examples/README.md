# Examples

```bash
pip install .
tanawub scenarios
tanawub baselines --scenario hetero1500
tanawub optimise --scenario hetero1500 --cap 1 --arabic-sheet   # minutes
tanawub optimise --scenario hetero1000 --cap 1 --rule status_quo --fast
tanawub simulate --scenario hetero1500 --schedule examples/schedule_example.json --arabic-sheet
tanawub serve --port 8766   # Arabic console + API
```

`schedule_example.json` is the strong equal-hours baseline rotation.
`scenario_example.json` shows the custom-scenario format accepted by
`--scenario-file` (subset rates + tank capacities; generate real ones
with `scripts/ingest_wntr.py`). Its numbers are illustrative only.
Note: `schedule_example.json` targets the 4-zone bundled benchmark;
the mini scenario has 2 zones, so pair it with a 2-zone schedule.
