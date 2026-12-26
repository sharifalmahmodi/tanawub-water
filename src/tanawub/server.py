"""HTTP API + Arabic RTL operations console (stdlib http.server).

Auth: optional Bearer token (TANAWUB_TOKEN).  The console is
read-only Arabic-first; optimisation runs through the API/CLI so
every number is reproducible.  No endpoint accepts household
identity or personal data.
"""
from __future__ import annotations

import hmac
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .hydraulics import bundled_scenario_names, load_bundled
from . import __version__
from .store import IdempotencyConflict
from .worker import process_one

MAX_BODY_BYTES = 1_000_000
DEFAULT_RATE_LIMIT_PER_MIN = 60


class RateLimiter:
    """Per-client token bucket for the expensive job endpoints.

    Capacity equals the per-minute allowance (burst-friendly for a
    planning session, hard ceiling over a minute).  ``per_minute``
    <= 0 disables limiting (trusted loopback / load testing).
    Buckets are pruned when full so a long-lived server does not
    accumulate one entry per historical client address.
    """

    def __init__(self, per_minute: int = DEFAULT_RATE_LIMIT_PER_MIN):
        self.per_minute = per_minute
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client: str, now: float | None = None):
        """Return (allowed, retry_after_seconds)."""
        if self.per_minute <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        refill = self.per_minute / 60.0
        with self._lock:
            if len(self._buckets) > 1024:
                self._buckets = {
                    k: v for k, v in self._buckets.items()
                    if now - v[1] < 120.0}
            tokens, seen = self._buckets.get(
                client, [float(self.per_minute), now])
            tokens = min(float(self.per_minute),
                         tokens + (now - seen) * refill)
            if tokens >= 1.0:
                self._buckets[client] = [tokens - 1.0, now]
                return True, 0
            self._buckets[client] = [tokens, now]
            return False, max(1, int((1.0 - tokens) / refill) + 1)

CONSOLE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>تناوب Tanawub: توزيع المياه المتقطع</title>
<style>body{font-family:system-ui,sans-serif;margin:2rem;background:#eef5f7;color:#0f2430}
.card{background:#fff;border:1px solid #cfe0e7;border-radius:12px;padding:1rem 1.25rem;margin:1rem 0}
table{border-collapse:collapse}td,th{border:1px solid #cfe0e7;padding:.35rem .7rem}
.badge{background:#0e6e8c;color:#fff;border-radius:999px;padding:.1rem .6rem}
pre{white-space:pre-wrap}</style></head>
<body><h1>تناوب Tanawub <span class="badge">TANAWUB</span></h1>
<p>منصة جدولة مناطق التوزيع المتقطع للمياه: جدول أسبوعي ثابت قابل للإعلان،
يُحسَّن لأفقر عُشر من السكان مع مراعاة خزانات الأسر والضغط.
محاكاة على شبكة مرجعية — ليست قياسًا ميدانيًا ولا تحل محل قرار المشغّل.</p>
<div class="card"><h2>السيناريوهات المرجعية</h2><div id="scen">…</div></div>
<div class="card"><h2>آخر الجداول المحسوبة</h2><div id="jobs">…</div></div>
<script>
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){
 const b=await(await fetch('/api/benchmark')).json();
 document.getElementById('scen').innerHTML='<p>'+esc(b.scenarios.join('، '))+'</p><p>'+esc(b.provenance)+'</p>';
 const j=await(await fetch('/api/jobs')).json();
 document.getElementById('jobs').innerHTML=j.jobs.slice(0,5).map(x=>{
   let r={}; try{r=JSON.parse(x.result||'{}')}catch(e){}
   const m=r.metrics?`أفقر عُشر ${r.metrics.worst10} لتر/فرد/أسبوع، غير ملبّى ${r.metrics.unmet}`:'';
   return `<p>${esc(x.kind)} — ${esc(x.status)} ${esc(m)}</p>`+(r.arabic_sheet?`<pre>${esc(r.arabic_sheet)}</pre>`:'')}).join('')||'لا جداول بعد';}
load();</script></body></html>"""

def _op(summary, responses=("200",)):
    return {"summary": summary,
            "responses": {c: {"description": d} for c, d in
                          zip(responses, ["OK"] + ["Error"] * 8)}}


def _job_op(summary):
    op = _op(summary, ("200", "400", "409", "413", "422", "429"))
    op["parameters"] = [{
        "name": "Idempotency-Key", "in": "header", "required": False,
        "schema": {"type": "string", "maxLength": 200},
        "description": "Retry-safe request identity: same key + "
                       "same payload replays the original job/result "
                       "without recompute; same key + different "
                       "payload is 409."}]
    op["requestBody"] = {"required": True, "content": {
        "application/json": {"schema": {"type": "object"}}}}
    return op


# OpenAPI 3.1 description of exactly the routes this module serves.
# Kept beside the handler (not a separate file) so the spec cannot
# silently drift from the implementation; a test asserts every path
# below is routed and every routed API path is described.
OPENAPI = {
    "openapi": "3.1.0",
    "info": {"title": "Tanawub API", "version": __version__,
             "description": "Intermittent water supply rotation "
                            "platform. Aggregate data only; no "
                            "household identity is accepted."},
    "paths": {
        "/health": {"get": _op("Service health")},
        "/metrics": {"get": _op("Prometheus-style job counts")},
        "/openapi.json": {"get": _op("This OpenAPI document")},
        "/api/benchmark": {"get": _op(
            "Bundled benchmark scenarios and hydraulics interaction",
            ("200", "401"))},
        "/api/scenarios": {"get": _op("Stored scenarios",
                                      ("200", "401"))},
        "/api/jobs": {"get": _op("Recent jobs", ("200", "401"))},
        "/api/jobs/{job_id}": {"get": {
            **_op("One job by id", ("200", "401", "404")),
            "parameters": [{"name": "job_id", "in": "path",
                            "required": True,
                            "schema": {"type": "integer"}}]}},
        "/api/optimise": {"post": _job_op(
            "Optimise a weekly rotation (TANAWUB)")},
        "/api/simulate": {"post": _job_op(
            "Simulate a given rotation schedule")},
        "/api/baselines": {"post": _job_op(
            "Equal-hours baseline rotations")},
    },
    "components": {"securitySchemes": {"bearerAuth": {
        "type": "http", "scheme": "bearer",
        "description": "Optional; required only when the server "
                       "is started with TANAWUB_TOKEN set."}}},
}


def make_handler(store, token: str | None = None,
                 rate_limit_per_min: int = DEFAULT_RATE_LIMIT_PER_MIN):
    limiter = RateLimiter(rate_limit_per_min)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json", close=False,
                  extra_headers=None):
            data = body if isinstance(body, bytes) else (
                json.dumps(body, ensure_ascii=False).encode()
                if ctype == "application/json" else body.encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in (extra_headers or {}).items():
                self.send_header(name, str(value))
            if close:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(data)

        def _auth_ok(self):
            if token is None:
                return True
            return hmac.compare_digest(
                self.headers.get("Authorization") or "",
                f"Bearer {token}")

        def do_GET(self):
            if self.path == "/":
                return self._send(200, CONSOLE, "text/html")
            if self.path == "/health":
                return self._send(200, {"status": "ok",
                                        "service": "tanawub",
                                        "time": time.time()})
            if self.path == "/openapi.json":
                return self._send(200, OPENAPI)
            if self.path == "/metrics":
                jobs = store.list_jobs(1000)
                return self._send(
                    200, f"# tanawub jobs\ntanawub_jobs_total {len(jobs)}\n",
                    "text/plain")
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if self.path == "/api/benchmark":
                cache, _diurnal, raw = load_bundled()
                return self._send(200, {
                    "scenarios": bundled_scenario_names(raw),
                    "junctions": cache.n_junctions,
                    "zones": cache.n_zones,
                    "interaction": cache.interaction_report(),
                    "provenance": cache.provenance})
            if self.path == "/api/scenarios":
                return self._send(200,
                                  {"scenarios": store.list_scenarios()})
            if self.path == "/api/jobs":
                return self._send(200, {"jobs": store.list_jobs(20)})
            if self.path.startswith("/api/jobs/"):
                try:
                    job_id = int(self.path.rsplit("/", 1)[1])
                except ValueError:
                    return self._send(404, {"error": "not found"})
                job = store.job(job_id)
                return self._send(200 if job else 404,
                                  job or {"error": "not found"})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            allowed, retry = limiter.allow(self.client_address[0])
            if not allowed:
                return self._send(
                    429, {"error": "rate limit exceeded",
                          "retry_after_seconds": retry},
                    extra_headers={"Retry-After": retry})
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._send(400, {"error": "invalid Content-Length"})
            if length < 0:
                return self._send(400, {"error": "invalid Content-Length"})
            if length > MAX_BODY_BYTES:
                # Drain a bounded prefix so the client finishes sending
                # and reliably receives the 413 instead of a broken
                # pipe; beyond the bound, close without reading (a
                # declared-huge body must not pin the handler).
                remaining = min(length, 4 * MAX_BODY_BYTES)
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                return self._send(413, {"error": "payload too large"},
                                  close=True)
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                return self._send(400, {"error": "invalid JSON"})
            kind = {"/api/optimise": "optimise",
                    "/api/simulate": "simulate",
                    "/api/baselines": "baselines"}.get(self.path)
            if kind is None:
                return self._send(404, {"error": "not found"})
            if not isinstance(payload, dict):
                return self._send(
                    400, {"error": "payload must be a JSON object"})
            if payload.get("kind", kind) != kind:
                return self._send(
                    400, {"error": f"payload kind "
                                   f"{payload.get('kind')!r} does "
                                   f"not match route kind {kind!r}"})
            payload.setdefault("kind", kind)
            key = self.headers.get("Idempotency-Key")
            created = True
            if key is not None:
                if not (1 <= len(key) <= 200) or any(
                        not (c.isascii() and (c.isalnum()
                             or c in "._:-")) for c in key):
                    return self._send(400, {"error":
                        "Idempotency-Key must be 1-200 chars of "
                        "[A-Za-z0-9._:-]"})
                try:
                    job_id, created = store.enqueue_idempotent(
                        kind, payload, key)
                except IdempotencyConflict as exc:
                    return self._send(409, {"error": str(exc)})
            else:
                job_id = store.enqueue(kind, payload)
            try:
                result = process_one(store, job_id)
            except Exception as exc:
                return self._send(422, {"error": str(exc),
                                        "job_id": job_id,
                                        "idempotent_replay":
                                            not created})
            return self._send(200, {"job_id": job_id,
                                    "result": result,
                                    "idempotent_replay": not created})

    return Handler


def serve(store, host: str = "127.0.0.1", port: int = 8766):
    token = os.environ.get("TANAWUB_TOKEN") or None
    try:
        rate = int(os.environ.get("TANAWUB_RATE_LIMIT_PER_MIN",
                                  DEFAULT_RATE_LIMIT_PER_MIN))
    except ValueError:
        rate = DEFAULT_RATE_LIMIT_PER_MIN
    server = ThreadingHTTPServer(
        (host, port), make_handler(store, token, rate))
    print(f"Tanawub console on http://{host}:{port} (auth "
          f"{'on' if token else 'off'})")
    server.serve_forever()
