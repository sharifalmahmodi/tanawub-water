"""SDK client for the Tanawub HTTP API (stdlib urllib)."""
from __future__ import annotations

import json
import urllib.request


class TanawubClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8766",
                 token: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _request(self, method: str, path: str, payload=None,
                 idempotency_key: str | None = None):
        data = (json.dumps(payload).encode()
                if payload is not None else None)
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.token}"}
                        if self.token else {}),
                     **({"Idempotency-Key": idempotency_key}
                        if idempotency_key else {})})
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())

    def health(self):
        return self._request("GET", "/health")

    def openapi(self):
        return self._request("GET", "/openapi.json")

    def benchmark(self):
        return self._request("GET", "/api/benchmark")

    def baselines(self, scenario: str = "hetero1500",
                  idempotency_key: str | None = None):
        return self._request("POST", "/api/baselines",
                             {"scenario": scenario},
                             idempotency_key=idempotency_key)

    def simulate(self, schedule: dict, scenario: str = "hetero1500",
                 rule: str = "deficit_first",
                 idempotency_key: str | None = None):
        return self._request("POST", "/api/simulate", {
            "scenario": scenario, "schedule": schedule, "rule": rule},
            idempotency_key=idempotency_key)

    def optimise(self, scenario: str = "hetero1500", cap: int = 1,
                 rule: str = "deficit_first", local_search: bool = True,
                 idempotency_key: str | None = None):
        return self._request("POST", "/api/optimise", {
            "scenario": scenario, "cap": cap, "rule": rule,
            "local_search": local_search},
            idempotency_key=idempotency_key)

    def job(self, job_id: int):
        return self._request("GET", f"/api/jobs/{job_id}")
