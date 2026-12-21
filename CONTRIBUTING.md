# Contributing

Issues and pull requests welcome. Ground rules:

- Every number in docs/README must reproduce from `scripts/evaluate.py`,
  `scripts/load_test.py`, or a test. No invented metrics.
- Simulation claims must stay labelled as simulation; benchmark networks
  are not utility networks.
- Run `python -m pytest tests -q` before submitting; tests need no network.
- New filling rules / objectives need an ablation against the current
  baselines on the bundled scenarios.
