"""Tanawub tests: no network, bundled benchmark + synthetic twins."""
import json
import random
import threading
import urllib.request

import pytest

from tanawub.analytics import (decile_profile, predictability,
                               tanker_proxy, weighted_gini)
from tanawub.client import TanawubClient
from tanawub.domain import (OptimiseConfig, Scenario, Schedule)
from tanawub.hydraulics import (RateCache, bundled_scenario,
                                bundled_scenario_names, load_bundled)
from tanawub.ingest import scenario_from_dict
from tanawub.report import arabic_sheet, english_summary
from tanawub.server import make_handler
from tanawub.store import Store
from tanawub.tanawub import (baseline_equal2, baseline_equal4, optimise,
                             optimise_stable, schedule_churn)
from tanawub.twin import Twin
from tanawub.worker import process_one, run_payload, validate_payload
from http.server import ThreadingHTTPServer

CACHE, DIURNAL, RAW = load_bundled()


def small_twin(weeks=2, seed=3, hetero=True):
    """2 zones x 3 junctions x 10 households synthetic twin."""
    rng = random.Random(seed)
    zone_j = [0, 0, 0, 1, 1, 1]
    caps = [(rng.uniform(400, 2500) if hetero else 1500.0)
            for _ in range(60)]
    scenario = Scenario(
        name="small", zone_j=zone_j, tank_cap=caps,
        pop=[50.0] * 60, hh=[10.0] * 60, households_per_junction=10)
    rates = [[0.0] * 6,
             [30000.0, 20000.0, 10000.0, 500.0, 0.0, 0.0],
             [500.0, 0.0, 0.0, 25000.0, 18000.0, 9000.0],
             [26000.0, 17000.0, 8000.0, 21000.0, 15000.0, 7000.0]]
    cache = RateCache(rates, zone_j)
    return Twin(scenario, cache, DIURNAL, weeks=weeks)


# -- bundled benchmark ----------------------------------------------
def test_bundled_scenarios_load_and_validate():
    names = bundled_scenario_names(RAW)
    assert {"hetero1500", "uniform1500", "hetero1000"} <= set(names)
    for name in names:
        sc = bundled_scenario(name, RAW)
        assert sc.n_junctions == 59 and sc.n_zones == 4
        assert sc.n_households == 2360
        assert sum(sc.pop) == pytest.approx(110914, rel=0.01)


def test_unknown_scenario_raises():
    with pytest.raises(KeyError):
        bundled_scenario("nope", RAW)


def test_hydraulic_interaction_all_on_delivers_less():
    rows = CACHE.interaction_report()
    assert len(rows) == 4
    for row in rows:
        assert row["all_on_change_pct"] < 0
        assert -10 < row["all_on_change_pct"] < -1


def test_own_zone_only_cache_zeroes_inactive():
    own = CACHE.own_zone_only()
    for j, z in enumerate(CACHE.zone_j):
        other = 1 << ((z + 1) % 4)
        assert own.rates[other][j] == 0.0
        assert own.rates[1 << z][j] == CACHE.rates[1 << z][j]


# -- twin semantics ---------------------------------------------------
def test_baselines_reproduce_validated_prototype():
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL)
    base = twin.simulate(baseline_equal2(), "status_quo")
    strong = twin.simulate(baseline_equal4(), "deficit_first")
    assert base.worst_decile_litres_per_capita_week == pytest.approx(
        169.55, abs=0.05)
    assert base.unmet_litres_per_capita_week == pytest.approx(
        101.97, abs=0.05)
    assert strong.worst_decile_litres_per_capita_week == pytest.approx(
        185.52, abs=0.05)
    assert strong.unmet_litres_per_capita_week == pytest.approx(
        86.26, abs=0.05)


def test_fast_twin_matches_reference_hourly():
    twin = small_twin(weeks=3)
    schedule = Schedule({0: (6, 54), 1: (30, 102)})
    for rule in ("status_quo", "deficit_first"):
        fast = twin.simulate(schedule, rule)
        ref = twin.simulate_reference(schedule, rule)
        assert fast.mean_litres_per_capita_week == pytest.approx(
            ref.mean_litres_per_capita_week, abs=1e-6)
        assert fast.worst_decile_litres_per_capita_week == pytest.approx(
            ref.worst_decile_litres_per_capita_week, abs=1e-6)
        assert fast.unmet_litres_per_capita_week == pytest.approx(
            ref.unmet_litres_per_capita_week, abs=1e-6)
        assert fast.empty_hours_per_household_week == pytest.approx(
            ref.empty_hours_per_household_week, abs=1e-6)


def test_no_supply_means_no_delivery_and_full_unmet():
    twin = small_twin(weeks=1)
    m = twin.simulate(Schedule({0: (), 1: ()}), "deficit_first")
    assert m.mean_litres_per_capita_week == 0.0
    # initial half-tank covers part of week 1 need (455 L/cap)
    assert 0 < m.unmet_litres_per_capita_week < 455


def test_deficit_first_helps_worst_decile_under_heterogeneity():
    twin = small_twin(weeks=4)
    schedule = Schedule({0: (6, 54), 1: (30, 102)})
    sq = twin.simulate(schedule, "status_quo")
    df = twin.simulate(schedule, "deficit_first")
    assert df.worst_decile_litres_per_capita_week >= \
        sq.worst_decile_litres_per_capita_week


def test_delivery_never_exceeds_need_plus_storage():
    twin = small_twin(weeks=2)
    m = twin.simulate(Schedule({0: (0, 6, 12, 18), 1: (24, 30, 36, 42)}),
                      "deficit_first")
    assert m.mean_litres_per_capita_week <= 455 + 1500


# -- schedule / optimiser ---------------------------------------------
def test_schedule_validation_overlap_and_cap():
    with pytest.raises(ValueError):
        Schedule({0: (6, 7)}).validate(4)
    with pytest.raises(ValueError):
        Schedule({0: (6,), 1: (6,)}).validate(2, cap=1)
    Schedule({0: (6,), 1: (12,)}).validate(2, cap=1)


def test_schedule_roundtrip_and_zone_hours():
    s = baseline_equal4()
    assert Schedule.from_dict(s.to_dict()).blocks == s.blocks
    assert set(s.zone_hours().values()) == {8}
    assert s.max_concurrency() >= 1


def test_optimise_respects_cap_and_equal_hours():
    twin = small_twin(weeks=2)
    result = optimise(twin, OptimiseConfig(
        cap=1, rule="deficit_first", blocks_per_zone=2))
    assert result.schedule.max_concurrency() <= 1
    assert set(result.schedule.zone_hours().values()) == {4}
    assert result.evaluations > 0


def test_optimise_beats_or_matches_greedy_only():
    twin = small_twin(weeks=2)
    greedy = optimise(twin, OptimiseConfig(
        cap=1, blocks_per_zone=2, local_search=False))
    full = optimise(twin, OptimiseConfig(
        cap=1, blocks_per_zone=2, local_search=True))
    assert full.metrics.objective() >= greedy.metrics.objective() - 1e-9
    assert full.greedy_objective == pytest.approx(
        greedy.metrics.objective(), abs=1e-6)


def test_optimise_schedule_only_mode_runs():
    twin = small_twin(weeks=2)
    result = optimise(twin, OptimiseConfig(
        cap=1, rule="status_quo", blocks_per_zone=2,
        local_search=False))
    assert result.config.rule == "status_quo"
    assert result.metrics.mean_litres_per_capita_week > 0


def test_optimise_unequal_hours_ablation():
    twin = small_twin(weeks=2)
    result = optimise(twin, OptimiseConfig(
        cap=1, blocks_per_zone=None, max_blocks_per_zone=3,
        total_blocks=4, local_search=False))
    assert sum(len(b) for b in result.schedule.blocks.values()) == 4


def test_optimise_config_validation():
    twin = small_twin()
    with pytest.raises(ValueError):
        optimise(twin, OptimiseConfig(cap=99))
    with pytest.raises(ValueError):
        optimise(twin, OptimiseConfig(rule="bogus"))


# -- analytics / report ------------------------------------------------
def test_gini_bounds_and_equality():
    assert weighted_gini([100.0] * 10, [1.0] * 10) == pytest.approx(0.0)
    assert 0.4 < weighted_gini([0.0] * 9 + [1000.0], [1.0] * 10) < 1.0
    deciles = decile_profile(list(range(100)), [1.0] * 100)
    assert len(deciles) == 10 and deciles == sorted(deciles)


def test_predictability_and_tanker_proxy_labelled():
    pred = predictability(baseline_equal4())
    assert pred["fixed_weekly_rotation"] is True
    assert pred["zones"]["0"]["sessions_per_week"] == 4
    proxy = tanker_proxy(80.0, 110914)
    assert proxy["proxy"] is True
    assert proxy["tanker_loads_equivalent_per_week"] > 0


def test_arabic_sheet_and_english_summary():
    twin = small_twin(weeks=1)
    schedule = Schedule({0: (6, 54), 1: (30, 102)})
    metrics = twin.simulate(schedule, "deficit_first")
    sheet = arabic_sheet(schedule, metrics, "small", "deficit_first")
    assert "تناوب" in sheet and "المنطقة 1" in sheet
    assert "محاكاة" in sheet  # simulation disclaimer present
    assert "worst decile" in english_summary(
        schedule, metrics, "small", "deficit_first")


# -- ingest / store / worker / API -------------------------------------
def test_scenario_from_dict_roundtrip():
    raw = {
        "name": "custom", "zone_j": [0, 1],
        "rates_lph": [[0, 0], [10000, 100], [100, 9000], [8000, 7000]],
        "diurnal": DIURNAL, "households_per_junction": 2,
        "tank_cap_litres": [1000, 500, 1200, 300],
        "pop_per_representative_household": [40, 60],
    }
    scenario, cache, diurnal = scenario_from_dict(raw)
    twin = Twin(scenario, cache, diurnal, weeks=1)
    m = twin.simulate(Schedule({0: (6,), 1: (12,)}), "deficit_first")
    assert m.mean_litres_per_capita_week > 0


def test_store_and_worker_job_lifecycle(tmp_path):
    store = Store(str(tmp_path / "t.db"))
    job_id = store.enqueue("baselines", {"scenario": "hetero1500"})
    result = process_one(store, job_id)
    assert result["baselines"]["strong_equal4_deficit"]["metrics"][
        "worst10"] == pytest.approx(185.52, abs=0.05)
    assert store.job(job_id)["status"] == "done"
    assert store.audit_log()


def test_worker_simulate_payload():
    out = run_payload({"kind": "simulate", "scenario": "uniform1500",
                       "schedule": baseline_equal4().to_dict(),
                       "rule": "deficit_first"})
    assert out["metrics"]["worst10"] == pytest.approx(324.92, abs=0.05)
    assert "تناوب" in out["arabic_sheet"]


def test_api_and_sdk_roundtrip(tmp_path):
    store = Store(str(tmp_path / "api.db"))
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store, token=None))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        client = TanawubClient(f"http://127.0.0.1:{port}")
        assert client.health()["service"] == "tanawub"
        bench = client.benchmark()
        assert bench["zones"] == 4 and "hetero1500" in bench["scenarios"]
        out = client.baselines("hetero1500")
        assert out["result"]["baselines"][
            "baseline_equal2_statusquo"]["metrics"]["worst10"] == \
            pytest.approx(169.55, abs=0.05)
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/") as resp:
            html = resp.read().decode()
        assert 'dir="rtl"' in html and "تناوب" in html
    finally:
        server.shutdown()


def test_api_auth_rejects_without_token(tmp_path):
    store = Store(str(tmp_path / "auth.db"))
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store, token="secret"))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/jobs")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        assert exc.value.code == 401
        client = TanawubClient(f"http://127.0.0.1:{port}", token="secret")
        assert client.benchmark()["zones"] == 4
    finally:
        server.shutdown()


def test_api_hardening(tmp_path):
    """Oversized body, bad job id and security headers (pre-release)."""
    store = Store(str(tmp_path / "hard.db"))
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store, token=None))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health") as resp:
            assert resp.headers["X-Content-Type-Options"] == "nosniff"
            assert resp.headers["X-Frame-Options"] == "DENY"
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/jobs/not-a-number")
        assert exc.value.code == 404
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/simulate",
            data=b"x" * 1_000_001,
            headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        assert exc.value.code == 413
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/") as resp:
            assert "const esc=" in resp.read().decode()
    finally:
        server.shutdown()


def test_store_migration_backup_restore(tmp_path):
    """Legacy v0 DB migrates in place; backup/restore round-trips;
    invalid backups are rejected without touching the destination."""
    import sqlite3
    legacy = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy)
    conn.executescript(
        "CREATE TABLE scenarios(id INTEGER PRIMARY KEY, name TEXT,"
        " fingerprint TEXT, created REAL);"
        "CREATE TABLE jobs(id INTEGER PRIMARY KEY, kind TEXT, payload TEXT,"
        " status TEXT, result TEXT, created REAL, finished REAL);"
        "CREATE TABLE audit(id INTEGER PRIMARY KEY, action TEXT,"
        " detail TEXT, created REAL);"
        "INSERT INTO scenarios(name,fingerprint,created)"
        " VALUES('old','abc',1.0);")
    conn.commit(); conn.close()
    store = Store(str(legacy))
    assert store.schema_version() == 2  # v2: idempotency_keys (0.5.0)
    assert store.list_scenarios()[0]["name"] == "old"  # rows preserved
    backup = tmp_path / "backup.db"
    store.backup(str(backup))
    restored = tmp_path / "restored.db"
    Store.restore(str(backup), str(restored))
    assert Store(str(restored)).list_scenarios()[0]["name"] == "old"
    with pytest.raises(FileExistsError):  # no silent clobber
        Store.restore(str(backup), str(restored))
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database")
    target = tmp_path / "keep.db"
    target.write_bytes(b"keep me")
    with pytest.raises(Exception):
        Store.restore(str(junk), str(target), force=True)
    assert target.read_bytes() == b"keep me"  # untouched on failure


def test_openapi_spec_matches_routed_paths(tmp_path):
    """Spec served live; every described path is a real route and
    the job endpoints document their error contract."""
    from tanawub.server import OPENAPI
    store = Store(str(tmp_path / "spec.db"))
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        spec = TanawubClient(f"http://127.0.0.1:{port}").openapi()
        assert spec == OPENAPI and spec["openapi"] == "3.1.0"
        assert set(spec["paths"]) == {
            "/health", "/metrics", "/openapi.json", "/api/benchmark",
            "/api/scenarios", "/api/jobs", "/api/jobs/{job_id}",
            "/api/optimise", "/api/simulate", "/api/baselines"}
        for path in ("/api/optimise", "/api/simulate",
                     "/api/baselines"):
            codes = spec["paths"][path]["post"]["responses"]
            assert {"200", "400", "413", "422"} <= set(codes)
        # Described GET routes really answer (not spec-only fiction).
        for path in ("/health", "/api/benchmark", "/api/scenarios",
                     "/api/jobs"):
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}{path}") as resp:
                assert resp.status == 200
    finally:
        server.shutdown()


def test_rate_limit_job_endpoints(tmp_path):
    """Burst beyond the per-minute allowance gets 429 + Retry-After;
    health stays unlimited; 0 disables limiting."""
    from tanawub.server import RateLimiter
    limiter = RateLimiter(per_minute=2)
    assert limiter.allow("1.2.3.4", now=100.0)[0]
    assert limiter.allow("1.2.3.4", now=100.0)[0]
    allowed, retry = limiter.allow("1.2.3.4", now=100.0)
    assert not allowed and retry >= 1
    assert limiter.allow("5.6.7.8", now=100.0)[0]      # per-client
    assert limiter.allow("1.2.3.4", now=160.0)[0]      # refilled
    assert RateLimiter(per_minute=0).allow("x", now=0.0)[0]

    store = Store(str(tmp_path / "rate.db"))
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(store, rate_limit_per_min=2))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        for _ in range(2):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/baselines",
                data=b'{"scenario": "hetero1500"}',
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 200
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/baselines",
            data=b'{"scenario": "hetero1500"}',
            headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req)
        assert exc.value.code == 429
        assert int(exc.value.headers["Retry-After"]) >= 1
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health") as resp:
            assert resp.status == 200  # health never limited
    finally:
        server.shutdown()


def test_store_concurrent_writes(tmp_path):
    """Threaded server + worker share one Store: parallel enqueue /
    audit / list must not raise sqlite threading/locking errors."""
    store = Store(str(tmp_path / "conc.db"))
    errors = []

    def hammer(n):
        try:
            for i in range(25):
                store.enqueue("simulate", {"n": n, "i": i})
                store.audit("test", f"{n}-{i}")
                store.list_jobs(5)
        except Exception as exc:  # noqa: BLE001 - collected, asserted
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(n,))
               for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(store.list_jobs(1000)) == 200
    assert len(store.audit_log(1000)) == 200


def test_optimise_guarded_never_worse_than_strong_baseline():
    from tanawub.tanawub import optimise_guarded
    twin = small_twin(weeks=2)
    result = optimise_guarded(twin, OptimiseConfig(
        cap=1, rule="deficit_first", blocks_per_zone=4,
        local_search=False))
    assert result.selected in ("tanawub", "strong_equal4")
    assert result.baseline_objective is not None
    assert result.metrics.objective() >= result.baseline_objective - 1e-9
    assert result.to_dict()["selected"] == result.selected


def test_optimise_guarded_rejects_other_budgets():
    from tanawub.tanawub import optimise_guarded
    twin = small_twin(weeks=2)
    with pytest.raises(ValueError):
        optimise_guarded(twin, OptimiseConfig(blocks_per_zone=2))


# -- input contract (0.4.0) ------------------------------------------
def test_scenario_cache_twin_contract_refusals():
    """NaN/negative/phantom inputs refused by name (0.4.0); before,
    they silently produced plausible-but-wrong metrics."""
    import copy as _copy
    from tanawub.domain import InputContractError
    nan = float("nan")
    sc = bundled_scenario("hetero1500", RAW)
    sc.tank_cap[0] = nan
    with pytest.raises(InputContractError):
        Twin(sc, CACHE, DIURNAL)
    sc = bundled_scenario("hetero1500", RAW)
    sc.hh = [-h for h in sc.hh]
    with pytest.raises(InputContractError):
        Twin(sc, CACHE, DIURNAL)
    sc = bundled_scenario("hetero1500", RAW)
    sc.need_litres_per_capita_day = -65.0
    with pytest.raises(InputContractError):
        Twin(sc, CACHE, DIURNAL)
    sc = bundled_scenario("hetero1500", RAW)
    sc.pop = [0.0] * len(sc.pop)
    with pytest.raises(InputContractError):
        Twin(sc, CACHE, DIURNAL)
    cache = _copy.deepcopy(CACHE)
    cache.rates[1][cache.zone_j.index(0)] = nan
    with pytest.raises(InputContractError):
        RateCache(cache.rates, cache.zone_j, cache.junctions)
    with pytest.raises(InputContractError):
        RateCache(CACHE.rates, CACHE.zone_j,
                  ["J1"] * CACHE.n_junctions)
    sc = bundled_scenario("hetero1500", RAW)
    sc.zone_j[sc.zone_j.index(0)] = 1  # scenario/cache mismatch
    with pytest.raises(InputContractError):
        Twin(sc, CACHE, DIURNAL)
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL)
    with pytest.raises(InputContractError):
        twin.simulate(baseline_equal4(), "deficit-first")  # typo rule
    with pytest.raises(InputContractError):
        Twin(bundled_scenario("hetero1500", RAW), CACHE,
             [-0.5] + list(DIURNAL[1:]))
    with pytest.raises(InputContractError):
        Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL,
             weeks=0)
    with pytest.raises(InputContractError):
        Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL,
             weeks=-1)


def test_schedule_identity_contract():
    """Missing zone, duplicate keys, non-2h duration and wrapped /
    mistyped starts refused; clean roundtrip unchanged."""
    from tanawub.domain import InputContractError
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL)
    missing = Schedule({z: s for z, s in
                        baseline_equal4().blocks.items() if z != 3})
    with pytest.raises(InputContractError):
        twin.simulate(missing, "deficit_first")
    # Explicit empty zone is legal (announced as no water).
    explicit = Schedule({**baseline_equal4().blocks, 3: ()})
    assert twin.simulate(explicit, "deficit_first") \
        .worst_decile_litres_per_capita_week == 0.0
    with pytest.raises(InputContractError):
        Schedule.from_dict({"0": [[6, 2]], "00": [[12, 2]]})
    with pytest.raises(InputContractError):
        Schedule.from_dict({"0": [[6, 4]]})
    with pytest.raises(InputContractError):
        Schedule({0: (168,)})
    with pytest.raises(InputContractError):
        Schedule.from_dict({"0": [[6.9, 2]]})
    with pytest.raises(InputContractError):
        Schedule.from_dict({"0": [[True, 2]]})
    assert Schedule.from_dict(baseline_equal4().to_dict()).blocks \
        == baseline_equal4().blocks


def test_optimise_config_contract():
    """Float/bool cap, NaN/negative weight, empty/off-grid starts
    and infeasible equal-hours refused by name."""
    from tanawub.domain import InputContractError
    twin = small_twin(weeks=1)
    for kwargs in ({"cap": 1.5}, {"cap": True},
                   {"blocks_per_zone": 4.5},
                   {"unmet_weight": float("nan")},
                   {"unmet_weight": -1.0},
                   {"starts": ()}, {"starts": (7, 13)},
                   {"starts": (6, 6)},
                   {"max_local_passes": -1},
                   {"blocks_per_zone": None, "total_blocks": -4},
                   {"cap": 1, "blocks_per_zone": 15}):
        with pytest.raises(InputContractError):
            optimise(twin, OptimiseConfig(
                local_search=False, **kwargs))


def test_worker_payload_contract():
    """Typo keys and silent coercions refused; clean payload runs."""
    from tanawub.domain import InputContractError
    import pathlib
    mini = json.loads(pathlib.Path(
        __file__).parent.parent.joinpath(
            "examples/scenario_example.json").read_text())
    for payload in (
            {"kind": "baselines", "scenario": "hetero1500",
             "caps": 2},
            {"kind": "baselines", "scenario": "hetero1500",
             "weeks": 2.5},
            {"kind": "optimise", "scenario_file": mini,
             "local_search": "false"},
            {"kind": "optimise", "scenario_file": mini, "cap": 1.9},
            {"kind": "optimise", "scenario_file": mini,
             "blocks_per_zone": "4"},
            {"kind": "optimise", "scenario_file": mini,
             "unmet_weight": float("nan")},
            {"kind": "simulate", "scenario": "hetero1500"}):
        with pytest.raises(InputContractError):
            run_payload(payload)
    out = run_payload({"kind": "baselines",
                       "scenario": "hetero1500"})
    assert out["baselines"]["strong_equal4_deficit"]["metrics"][
        "worst10"] == pytest.approx(185.52, abs=0.01)


def test_server_payload_contract_400(tmp_path):
    """Non-object body and route/payload kind conflict are HTTP
    400, not a handler crash or a silently overridden kind."""
    store = Store(str(tmp_path / "contract.db"))
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store))
    thread = threading.Thread(target=server.serve_forever,
                              daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        for body in (b"[1, 2]",
                     b'{"kind": "optimise",'
                     b' "scenario": "hetero1500"}'):
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/simulate", data=body,
                headers={"Content-Type": "application/json"})
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(req)
            assert exc.value.code == 400
    finally:
        server.shutdown()


def test_cli_contract_error_exit_2_and_clean_controls(capsys):
    """CLI contract failures exit 2 with a named error; clean
    headline metrics byte-identical to the published values."""
    from tanawub.cli import main
    with pytest.raises(SystemExit) as exc:
        main(["baselines", "--scenario", "hetero1500",
              "--weeks", "0"])
    assert exc.value.code == 2
    assert "weeks" in capsys.readouterr().err
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL)
    assert twin.simulate(baseline_equal4(),
                         "deficit_first").to_dict() == {
        "mean": 356.65, "worst10": 185.52, "unmet": 86.26,
        "empty_h": 33.29}


# -- idempotency (0.5.0) ---------------------------------------------
def test_enqueue_idempotent_replay_and_conflict(tmp_path):
    from tanawub.store import IdempotencyConflict
    store = Store(str(tmp_path / "idem.db"))
    job_id, created = store.enqueue_idempotent(
        "baselines", {"kind": "baselines", "weeks": 1}, "k1")
    assert created
    again, created2 = store.enqueue_idempotent(
        "baselines", {"weeks": 1, "kind": "baselines"}, "k1")
    assert again == job_id and not created2  # key order irrelevant
    assert len(store.list_jobs(10)) == 1
    with pytest.raises(IdempotencyConflict):
        store.enqueue_idempotent(
            "baselines", {"kind": "baselines", "weeks": 2}, "k1")
    with pytest.raises(IdempotencyConflict):
        store.enqueue_idempotent(
            "optimise", {"kind": "baselines", "weeks": 1}, "k1")
    assert store.schema_version() == 2


def test_process_one_never_reexecutes_done_or_failed(tmp_path):
    store = Store(str(tmp_path / "once.db"))
    job_id = store.enqueue("baselines", {"weeks": 1})
    first = process_one(store, job_id)
    audit_len = len(store.audit_log(100))
    assert process_one(store, job_id) == first
    assert len(store.audit_log(100)) == audit_len
    bad = store.enqueue("baselines", {"weeks": 0})
    with pytest.raises(Exception):
        process_one(store, bad)
    audit_len = len(store.audit_log(100))
    with pytest.raises(Exception):
        process_one(store, bad)  # recorded failure, no recompute
    assert len(store.audit_log(100)) == audit_len


def test_api_idempotency_key_replay_conflict_and_invalid(tmp_path):
    import json as _json
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    from tanawub.server import make_handler
    store = Store(str(tmp_path / "api.db"))
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(store, None, 0))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever,
                              daemon=True)
    thread.start()

    def post(payload, key=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/baselines",
            data=_json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     **({"Idempotency-Key": key} if key else {})})
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, _json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, _json.loads(exc.read())

    try:
        s1, r1 = post({"weeks": 1}, "retry-1")
        s2, r2 = post({"weeks": 1}, "retry-1")
        assert (s1, s2) == (200, 200)
        assert r1["job_id"] == r2["job_id"]
        assert r1["idempotent_replay"] is False
        assert r2["idempotent_replay"] is True
        assert r1["result"] == r2["result"]
        assert len(store.list_jobs(10)) == 1
        s3, _ = post({"weeks": 2}, "retry-1")
        assert s3 == 409
        s4, _ = post({"weeks": 1}, "bad key")
        assert s4 == 400
        _, n1 = post({"weeks": 1})
        _, n2 = post({"weeks": 1})
        assert n1["job_id"] != n2["job_id"]  # no key: unchanged
    finally:
        server.shutdown()


def test_equity_gate_pass_fail_and_refusals():
    from tanawub.domain import InputContractError, Metrics
    from tanawub.gate import compare_metrics
    base = Metrics(356.65, 185.52, 86.26, 33.29)
    better = Metrics(354.26, 232.74, 79.41, 30.98)
    worse = Metrics(340.16, 175.16, 94.88, 36.42)
    assert compare_metrics(base, better)["passed"] is True
    verdict = compare_metrics(base, worse)
    assert verdict["passed"] is False
    assert len(verdict["violations"]) == 2
    # Mean rising cannot hide a worst-decile collapse.
    sneaky = Metrics(400.0, 150.0, 86.26, 33.29)
    assert compare_metrics(base, sneaky)["passed"] is False
    # Floor and threshold validation refuse by name.
    assert compare_metrics(base, better, min_worst_decile=300)["passed"] is False
    for kwargs in ({"max_worst_drop_pct": -1}, {"max_unmet_increase_pct": True},
                   {"min_worst_decile": float("nan")}):
        try:
            compare_metrics(base, better, **kwargs)
        except InputContractError:
            pass
        else:
            raise AssertionError(f"gate accepted {kwargs}")


def test_equity_gate_cli_exit_codes():
    import subprocess
    import sys
    root = __file__.rsplit("/tests/", 1)[0]
    def run(candidate):
        return subprocess.run(
            [sys.executable, "-m", "tanawub", "gate",
             "--baseline-schedule", "examples/ci-gate/baseline-schedule.json",
             "--candidate-schedule", candidate],
            cwd=root, capture_output=True, text=True,
            env={"PATH": "/usr/bin:/bin", "PYTHONPATH": "src"})
    ok = run("examples/ci-gate/candidate-improved.json")
    assert ok.returncode == 0 and "gate PASS" in ok.stdout
    bad = run("examples/ci-gate/candidate-regressed.json")
    assert bad.returncode == 1 and "gate FAIL" in bad.stdout
    missing = run("examples/ci-gate/nope.json")
    assert missing.returncode == 2


# -- stability-aware re-optimisation (0.7.0) -------------------------
def test_schedule_churn_counts_announced_blocks():
    from tanawub.domain import InputContractError
    previous = Schedule({0: (6, 54), 1: (30, 102)})
    same = schedule_churn(previous, previous)
    assert same["changed_blocks"] == 0
    assert same["changed_fraction"] == 0.0
    moved = schedule_churn(previous, Schedule({0: (6, 60),
                                               1: (36, 102)}))
    assert moved["changed_blocks"] == 2
    assert moved["removed_blocks"] == 2
    assert moved["total_blocks"] == 4
    assert moved["per_zone_changed"] == {"0": 1, "1": 1}
    with pytest.raises(InputContractError):
        schedule_churn(previous, {"0": [[6, 2]]})


def test_optimise_stable_penalty_prices_announced_blocks():
    twin = small_twin(weeks=2)
    previous = Schedule({0: (6, 54), 1: (30, 102)})
    config = OptimiseConfig(cap=1, blocks_per_zone=2)
    announced_objective = twin.simulate(
        previous, "deficit_first").objective()
    # A prohibitive penalty returns the announced rotation unchanged.
    frozen = optimise_stable(twin, previous, churn_penalty=1e6,
                             config=config)
    assert frozen.schedule.blocks == previous.blocks
    assert frozen.churn["changed_blocks"] == 0
    # At the shipped penalty the penalised objective never regresses
    # below the announced schedule, and equal hours / cap hold.
    result = optimise_stable(twin, previous, config=config)
    assert result.selected == "tanawub_stable"
    assert result.schedule.max_concurrency() <= 1
    assert set(result.schedule.zone_hours().values()) == {4}
    assert result.metrics.objective() \
        - result.churn_penalty * result.churn["changed_blocks"] \
        >= announced_objective - 1e-9
    assert result.to_dict()["churn"] == result.churn
    # Zero penalty is plain local search from the announced start:
    # raw objective at least the announced schedule's.
    free = optimise_stable(twin, previous, churn_penalty=0.0,
                           config=config)
    assert free.metrics.objective() >= announced_objective - 1e-9


def test_optimise_stable_refusals_and_payload_contract():
    import subprocess
    import sys

    from tanawub.domain import InputContractError
    twin = small_twin(weeks=2)
    previous = Schedule({0: (6, 54), 1: (30, 102)})
    config = OptimiseConfig(cap=1, blocks_per_zone=2)
    for kwargs in ({"churn_penalty": -1.0},
                   {"churn_penalty": float("nan")},
                   {"churn_penalty": True}):
        with pytest.raises(InputContractError):
            optimise_stable(twin, previous, config=config, **kwargs)
    # Announced budget mismatch, unequal-hours mode and local search
    # off are refused by name, not silently reinterpreted.
    with pytest.raises(InputContractError):
        optimise_stable(twin, Schedule({0: (6,), 1: (30, 102)}),
                        config=config)
    with pytest.raises(InputContractError):
        optimise_stable(twin, previous, config=OptimiseConfig(
            cap=1, blocks_per_zone=None))
    with pytest.raises(InputContractError):
        optimise_stable(twin, previous, config=OptimiseConfig(
            cap=1, blocks_per_zone=2, local_search=False))
    with pytest.raises(InputContractError):
        optimise_stable(twin, Schedule({0: (6, 54), 1: (30, 102),
                                       2: (12, 60)}), config=config)
    # Worker payload: penalty without an announced schedule, and a
    # negative penalty, refuse; the pair together validates.
    with pytest.raises(InputContractError):
        validate_payload({"kind": "optimise", "churn_penalty": 3.0})
    with pytest.raises(InputContractError):
        validate_payload({"kind": "optimise",
                          "previous_schedule": previous.to_dict(),
                          "churn_penalty": -1.0})
    assert validate_payload(
        {"kind": "optimise",
         "previous_schedule": previous.to_dict(),
         "churn_penalty": 3.0}) == "optimise"
    # CLI: --churn-penalty alone exits 2 naming the missing schedule.
    root = __file__.rsplit("/tests/", 1)[0]
    proc = subprocess.run(
        [sys.executable, "-m", "tanawub", "optimise",
         "--churn-penalty", "3.0"],
        cwd=root, capture_output=True, text=True,
        env={"PATH": "/usr/bin:/bin", "PYTHONPATH": "src"})
    assert proc.returncode == 2
    assert "previous-schedule" in proc.stderr


# -- equity-gate integrity (0.8.0) ------------------------------------
def test_metrics_construction_refuses_corrupted_values():
    """NaN/inf/negative/bool/string metrics and empty hours beyond
    the 168-hour week refuse by name at construction; valid metrics
    and the all-empty boundary are unchanged."""
    from tanawub.domain import InputContractError, Metrics
    valid = Metrics(356.65, 185.52, 86.26, 33.29)
    assert valid.objective() == pytest.approx(142.39)
    assert Metrics(0.0, 0.0, 0.0, 168.0).empty_hours_per_household_week \
        == 168.0
    for args in ((356.65, float("nan"), 86.26, 33.29),
                 (356.65, float("inf"), 86.26, 33.29),
                 (356.65, 185.52, float("nan"), 33.29),
                 (-1.0, 185.52, 86.26, 33.29),
                 (356.65, 185.52, -5.0, 33.29),
                 (356.65, 185.52, 86.26, 999.0),
                 (356.65, True, 86.26, 33.29),
                 (356.65, "185", 86.26, 33.29)):
        with pytest.raises(InputContractError):
            Metrics(*args)


def test_gate_refuses_bypass_mutated_metrics():
    """A mutated/bypass-constructed Metrics object cannot disarm
    the gate: NaN comparisons are all False, so compare_metrics
    re-validates both objects instead of passing silently."""
    from tanawub.domain import InputContractError, Metrics
    from tanawub.gate import compare_metrics
    base = Metrics(356.65, 185.52, 86.26, 33.29)
    for field, value in (
            ("worst_decile_litres_per_capita_week", float("nan")),
            ("unmet_litres_per_capita_week", float("nan")),
            ("worst_decile_litres_per_capita_week", "185")):
        corrupted = Metrics(356.65, 185.52, 86.26, 33.29)
        object.__setattr__(corrupted, field, value)
        with pytest.raises(InputContractError):
            compare_metrics(base, corrupted)
        with pytest.raises(InputContractError):
            compare_metrics(corrupted, base)
    with pytest.raises(InputContractError):
        compare_metrics(base, {"worst10": 185.52})


def test_gate_zero_baseline_strict_json_and_unmet_still_fails(
        tmp_path, capsys):
    """Percentage change from a zero baseline is null (undefined),
    never +inf: the verdict is strict-JSON serialisable, unmet
    rising from zero still fails, worst-decile rising from zero
    still passes, and CLI text prints n/a instead of crashing."""
    from tanawub.cli import main
    from tanawub.domain import Metrics
    from tanawub.gate import compare_metrics
    zero = Metrics(0.0, 0.0, 0.0, 168.0)
    verdict = compare_metrics(zero, Metrics(100.0, 50.0, 10.0, 10.0))
    assert verdict["passed"] is False
    assert verdict["worst_decile_change_pct"] is None
    assert verdict["unmet_change_pct"] is None
    json.dumps(verdict, allow_nan=False)  # strict JSON, no Infinity
    rising = compare_metrics(zero, Metrics(100.0, 50.0, 0.0, 10.0))
    assert rising["passed"] is True
    # CLI: all-empty baseline (worst10 exactly 0) vs a real rotation.
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps(
        {str(z): [] for z in range(4)}), encoding="utf-8")
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps(baseline_equal4().to_dict()),
                         encoding="utf-8")
    main(["gate", "--baseline-schedule", str(empty),
          "--candidate-schedule", str(candidate)])
    out = capsys.readouterr().out
    assert "n/a (zero baseline)" in out
    assert "gate PASS" in out


def test_twin_overflow_refuses_by_name_instead_of_nan_metrics():
    """Finite-but-huge need overflows inside the twin; simulate
    refuses by name instead of returning NaN unmet/objective that
    the gate would pass against itself (0.7.0 behaviour)."""
    import dataclasses

    from tanawub.domain import InputContractError
    scenario = dataclasses.replace(
        bundled_scenario("hetero1500", RAW),
        need_litres_per_capita_day=1e308)
    twin = Twin(scenario, CACHE, DIURNAL, weeks=1)
    with pytest.raises(InputContractError, match="unmet"):
        twin.simulate(baseline_equal4(), "deficit_first")


# -- resource envelope (0.9.0) ---------------------------------------
def test_weeks_envelope_refuses_amplification_by_name(capsys):
    """weeks had a lower bound but no upper bound: one small integer
    allocated weeks*168 prefix entries (weeks=20,000 measured
    +250 MB RSS at Twin construction on 0.8.0)."""
    from tanawub.cli import main
    from tanawub.domain import MAX_WEEKS, InputContractError
    assert MAX_WEEKS == 52
    for weeks in (53, 1000, 1_000_000):
        with pytest.raises(InputContractError, match="weeks"):
            validate_payload({"kind": "baselines", "weeks": weeks})
        with pytest.raises(InputContractError, match="weeks"):
            Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL,
                 weeks=weeks)
    with pytest.raises(SystemExit) as exc:
        main(["baselines", "--scenario", "hetero1500",
              "--weeks", "1000000"])
    assert exc.value.code == 2
    assert "weeks" in capsys.readouterr().err
    # Boundary stays legal: a full year constructs.
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL,
                weeks=52)
    assert twin.hours == 52 * 168


def test_zone_envelope_refuses_before_range_or_mask_allocation():
    """Unbounded zone ids built set(range(max+1)), multi-megabyte
    errors and 1 << zone masks on 0.8.0."""
    from tanawub.domain import (MAX_ZONES, InputContractError,
                                validate_zone_j)
    assert MAX_ZONES == 16
    assert validate_zone_j(list(range(16))) == 16
    assert Schedule({15: (0,)}).zones == [15]
    for zone_j in ([0, 16], [0, 5_000_000]):
        with pytest.raises(InputContractError, match="envelope") as e:
            validate_zone_j(zone_j)
        assert len(str(e.value)) < 300
    for zone in (16, 10_000_000):
        with pytest.raises(InputContractError, match="envelope"):
            Schedule({zone: (0,)})


def test_ingest_households_per_junction_checked_before_extension():
    """households_per_junction extended pop/hh before the length
    contract on 0.8.0; now lengths refuse first, allocation stays
    proportional to supplied input."""
    from tanawub.domain import InputContractError
    base = {"zone_j": [0], "rates_lph": [[0.0], [1000.0]],
            "diurnal": [1] * 24, "tank_cap_litres": [1000.0],
            "pop_per_representative_household": [50.0]}
    for h_per_j in (2_000_000, 1_000_000_000):
        with pytest.raises(InputContractError,
                           match="before any list extension"):
            scenario_from_dict(
                {**base, "households_per_junction": h_per_j})
    scenario, _cache, _diurnal = scenario_from_dict(
        {**base, "tank_cap_litres": [1000.0, 800.0],
         "households_per_junction": 2})
    assert scenario.n_households == 2


def test_resource_envelope_controls_unchanged():
    """Valid payloads and the bundled strong control are untouched."""
    assert validate_payload({"kind": "baselines", "weeks": 6}) == \
        "baselines"
    twin = Twin(bundled_scenario("hetero1500", RAW), CACHE, DIURNAL)
    assert twin.simulate(baseline_equal4(),
                         "deficit_first").to_dict() == {
        "mean": 356.65, "worst10": 185.52, "unmet": 86.26,
        "empty_h": 33.29}
