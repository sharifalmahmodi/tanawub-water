# CI equity gate fixtures

`baseline-schedule.json` is the strong equal4 baseline on the bundled
`hetero1500` scenario (worst decile 185.52, unmet 86.26 L/capita/week).

- `candidate-improved.json` passes the gate (worst decile +25.45%,
  unmet -7.94%). It is a test fixture that concentrates blocks in the
  early week; operational constraints outside the twin (announceability,
  staffing, source availability) are not modelled, so it is not a
  recommended rotation.
- `candidate-regressed.json` opens every zone at the same hours and
  fails the gate (worst decile -5.58%, unmet +10.00%, exit 1).

```bash
tanawub gate --baseline-schedule examples/ci-gate/baseline-schedule.json \
  --candidate-schedule examples/ci-gate/candidate-regressed.json
```
