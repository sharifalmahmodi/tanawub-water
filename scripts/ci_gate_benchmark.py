"""CI equity gate benchmark (0.6.0): legacy gap + fixed gate on fixtures.

Legacy behaviour was measured live on unmodified 0.5.0 before this code
existed (recorded below, not re-run): `tanawub gate` was an invalid
choice (exit 2), there was no action.yml, and `simulate` exited 0 for
every valid schedule. This script runs the shipped gate on the
examples/ci-gate fixtures and writes docs/ci-gate.json.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(candidate, *extra):
    start = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "tanawub", "gate",
         "--baseline-schedule", "examples/ci-gate/baseline-schedule.json",
         "--candidate-schedule", candidate, "--format", "json", *extra],
        cwd=ROOT, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "PYTHONPATH": "src"})
    return proc, round(time.time() - start, 3)


def main():
    improved, t1 = run("examples/ci-gate/candidate-improved.json")
    regressed, t2 = run("examples/ci-gate/candidate-regressed.json")
    floor, _ = run("examples/ci-gate/candidate-improved.json",
                   "--min-worst-decile", "300")
    missing, _ = run("examples/ci-gate/nope.json")
    result = {
        "legacy_0_5_0_measured_live": {
            "gate_subcommand": "invalid choice, exit 2",
            "action_yml": "absent",
            "simulate_exit_for_valid_schedule": 0,
        },
        "scenario": "hetero1500",
        "improved": {"exit": improved.returncode, "seconds": t1,
                     **json.loads(improved.stdout)},
        "regressed": {"exit": regressed.returncode, "seconds": t2,
                      **json.loads(regressed.stdout)},
        "floor_300_exit": floor.returncode,
        "missing_file_exit": missing.returncode,
        "residual": "twin simulation policy gate; thresholds are operator "
                    "choice; passing is not field evidence",
    }
    out = ROOT / "docs" / "ci-gate.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
