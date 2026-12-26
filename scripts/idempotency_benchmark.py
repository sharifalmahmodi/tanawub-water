"""Idempotency benchmark (0.5.0).

Pre-registered before measuring: a client retry after a dropped
connection must not duplicate a job.  Legacy 0.4.0 behaviour below
was measured live on the unmodified code (2026-12-26) with exactly
this probe sequence; the fixed column is re-measured on every run
against a real threaded HTTP server + SQLite store.

Legacy (0.4.0, measured live): same payload+key twice -> job_ids
1,2 (2 jobs); same key + different payload -> 200, job 3 (silently
accepted); process_one on a done job re-executed (audit 3 -> 4);
4 concurrent same-key POSTs -> job_ids 4,5,6,7 (7 jobs total).
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tanawub.server import make_handler  # noqa: E402
from tanawub.store import Store  # noqa: E402
from tanawub.worker import process_one  # noqa: E402

LEGACY = {
    "same_key_same_payload": {"statuses": [200, 200],
                              "job_ids": [1, 2], "jobs": 2},
    "same_key_diff_payload": {"status": 200, "job_id": 3, "jobs": 3},
    "process_one_done_job": {"reexecuted": True, "audit_before": 3,
                             "audit_after": 4},
    "concurrent_same_key_x4": {"job_ids": [4, 5, 6, 7],
                               "jobs_total": 7},
}


def main() -> dict:
    store = Store(tempfile.mktemp(suffix=".db"))
    srv = ThreadingHTTPServer(("127.0.0.1", 0),
                              make_handler(store, None, 0))
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def post(payload, key=None, path="/api/baselines"):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     **({"Idempotency-Key": key} if key else {})})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    try:
        payload = {"weeks": 1}
        s1, r1 = post(payload, "retry-1")
        s2, r2 = post(payload, "retry-1")
        fixed = {"same_key_same_payload": {
            "statuses": [s1, s2],
            "job_ids": [r1.get("job_id"), r2.get("job_id")],
            "replay_flags": [r1.get("idempotent_replay"),
                             r2.get("idempotent_replay")],
            "results_identical": r1.get("result") == r2.get("result"),
            "jobs": len(store.list_jobs(100))}}
        s3, r3 = post({"weeks": 2}, "retry-1")
        fixed["same_key_diff_payload"] = {
            "status": s3, "error": r3.get("error"),
            "jobs": len(store.list_jobs(100))}
        s_bad, _ = post(payload, "bad key with spaces")
        fixed["invalid_key"] = {"status": s_bad}
        before = len(store.audit_log(1000))
        process_one(store, r1["job_id"])
        fixed["process_one_done_job"] = {
            "reexecuted": len(store.audit_log(1000)) != before,
            "audit_before": before,
            "audit_after": len(store.audit_log(1000))}
        results = []
        threads = [threading.Thread(
            target=lambda: results.append(post(payload, "conc-1")))
            for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        fixed["concurrent_same_key_x4"] = {
            "job_ids": sorted(r.get("job_id") for _, r in results),
            "jobs_total": len(store.list_jobs(100))}
        # No key: behaviour unchanged (each POST is a new job).
        _, n1 = post(payload)
        _, n2 = post(payload)
        fixed["no_key_unchanged"] = {
            "job_ids": [n1.get("job_id"), n2.get("job_id")],
            "distinct": n1.get("job_id") != n2.get("job_id")}
        # Failed job replay: recorded failure, no recompute.
        f1s, f1 = post({"weeks": 0}, "fail-1")
        jobs_before = len(store.list_jobs(100))
        f2s, f2 = post({"weeks": 0}, "fail-1")
        fixed["failed_job_replay"] = {
            "statuses": [f1s, f2s],
            "job_ids": [f1.get("job_id"), f2.get("job_id")],
            "replay": f2.get("idempotent_replay"),
            "jobs_added_on_replay":
                len(store.list_jobs(100)) - jobs_before}
    finally:
        srv.shutdown()
    out = {"benchmark": "idempotency", "version": "0.5.0",
           "legacy_0_4_0_measured_live": LEGACY, "fixed": fixed}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return out


if __name__ == "__main__":
    main()
