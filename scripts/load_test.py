"""Measure simulator / optimiser / API throughput -> docs/load.json.

Numbers are from this machine at run time; re-run to refresh.
Optimiser throughput uses greedy-only search on the full benchmark
(the full greedy+local-search runtime is in docs/evaluation.json).
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tanawub.domain import OptimiseConfig
from tanawub.hydraulics import bundled_scenario, load_bundled
from tanawub.server import make_handler
from tanawub.store import Store
from tanawub.tanawub import baseline_equal4, optimise
from tanawub.twin import Twin


def main() -> None:
    cache, diurnal, raw = load_bundled()
    twin = Twin(bundled_scenario("hetero1500", raw), cache, diurnal)
    schedule = baseline_equal4()

    n = 20
    t0 = time.perf_counter()
    for _ in range(n):
        twin.simulate(schedule, "deficit_first")
    sim_s = (time.perf_counter() - t0) / n

    t0 = time.perf_counter()
    greedy = optimise(twin, OptimiseConfig(cap=1, local_search=False))
    greedy_s = time.perf_counter() - t0

    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "load.db"))
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     make_handler(store, token=None))
        threading.Thread(target=server.serve_forever,
                         daemon=True).start()
        port = server.server_address[1]
        requests = 200
        t0 = time.perf_counter()
        for _ in range(requests):
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/health") as resp:
                resp.read()
        api_s = time.perf_counter() - t0
        server.shutdown()

    out = {
        "benchmark_households": twin.scenario.n_households,
        "benchmark_junctions": twin.scenario.n_junctions,
        "simulate_seconds_per_6week_run": round(sim_s, 4),
        "simulate_runs_per_second": round(1.0 / sim_s, 2),
        "greedy_only_optimise_seconds": round(greedy_s, 2),
        "greedy_only_evaluations": greedy.evaluations,
        "api_health_requests_per_second": round(requests / api_s, 1),
        "note": "single process, this machine; full greedy+local-"
                "search runtime per scenario in docs/evaluation.json",
    }
    path = (Path(__file__).resolve().parent.parent
            / "docs" / "load.json")
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
