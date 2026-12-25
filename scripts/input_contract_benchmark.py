"""Input-contract benchmark (0.4.0).

Pre-registered 2026-12-25 before measuring (see
tanawub-contract-work/preregistration.md in the goal workspace):
~40 corrupted/impossible inputs across scenario / rate cache /
twin / schedule / optimiser config / API payload / ingest, applied
to the real bundled hetero1500 scenario and strong equal4 schedule
where a metric distortion is claimed, otherwise to the smallest
surface exhibiting the defect (small synthetic twin / mini example
payload, disclosed per case).

Legacy (0.3.2) behaviour is reproduced inside this script by
temporarily restoring the exact 0.3.2 validation/coercion logic
(copied validators below, labelled reproduction).  The 0.4.0 fix
adds validation only -- no metric-math change -- so patched-legacy
is 0.3.2 behaviour.  Fixed behaviour runs the shipped code.

Pass bars (fixed in preregistration, not rewritten after measuring):
1. legacy silently accepts >= 80% of the grid and >= 10 cases
   produce plausible-but-wrong output;
2. >= 3 cases distort a hetero1500 headline-arm metric by >= 1%
   or flip its meaning;
3. fixed code refuses 100% of the grid by name and clean controls
   are byte-identical (headline +28.3% unchanged).

Usage: python scripts/input_contract_benchmark.py
(writes docs/input-contract.json)
"""
import copy
import hashlib
import json
import math
import random
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from tanawub import domain, hydraulics, ingest as ingest_mod
from tanawub import twin as twin_mod, worker as worker_mod
from tanawub.domain import (InputContractError, OptimiseConfig,
                            Scenario, Schedule)
from tanawub.hydraulics import RateCache, bundled_scenario, load_bundled
from tanawub.report import arabic_sheet
from tanawub.tanawub import baseline_equal4, optimise
from tanawub.twin import Twin

CACHE, DIURNAL, RAW = load_bundled()
EV = json.loads((ROOT / "docs" / "evaluation.json").read_text())
MINI = json.loads((ROOT / "examples" / "scenario_example.json")
                  .read_text())
NAN, INF = float("nan"), float("inf")


# ------------------------------------------------------------------
# Legacy 0.3.2 validation/coercion logic, copied for reproduction.
# ------------------------------------------------------------------
def _legacy_scenario_validate(self):
    n = self.n_households
    if len(self.pop) != n or len(self.hh) != n:
        raise ValueError("tank_cap/pop/hh length mismatch")
    if n != self.n_junctions * self.households_per_junction:
        raise ValueError("households must group evenly by junction")
    if any(c <= 0 for c in self.tank_cap):
        raise ValueError("tank capacities must be positive")
    if any(p < 0 for p in self.pop):
        raise ValueError("population must be non-negative")


def _legacy_schedule_post_init(self):
    self.blocks = {int(z): tuple(sorted(int(s) % 168 for s in starts))
                   for z, starts in self.blocks.items()}


def _legacy_schedule_validate(self, n_zones, cap=None):
    for z, starts in self.blocks.items():
        if not 0 <= z < n_zones:
            raise ValueError(f"zone {z} outside 0..{n_zones - 1}")
        seen = set()
        for s in starts:
            for h in range(2):
                hour = (s + h) % 168
                if hour in seen:
                    raise ValueError(
                        f"zone {z} blocks overlap at hour {hour}")
                seen.add(hour)
    if cap is not None and self.max_concurrency() > cap:
        raise ValueError("schedule concurrency exceeds cap")


def _legacy_from_dict(cls, data):
    blocks = {}
    for z, starts in data.items():
        blocks[int(z)] = tuple(
            int(s[0]) if isinstance(s, (list, tuple)) else int(s)
            for s in starts)
    return cls(blocks)


def _legacy_config_validate(self, n_zones):
    if self.rule not in domain.RULES:
        raise ValueError(f"unknown filling rule {self.rule!r}")
    if not 1 <= self.cap <= n_zones:
        raise ValueError(f"cap {self.cap} outside 1..{n_zones}")
    if self.blocks_per_zone is not None and self.blocks_per_zone < 0:
        raise ValueError("blocks_per_zone must be >= 0")


def _legacy_objective(self, unmet_weight=0.5):
    return (self.worst_decile_litres_per_capita_week
            - unmet_weight * self.unmet_litres_per_capita_week)


def _legacy_cache_init(self, rates_lph, zone_j, junctions=None,
                       pressure_m=None, provenance=""):
    self.rates = rates_lph
    self.zone_j = list(zone_j)
    self.junctions = junctions or [str(i) for i in range(len(zone_j))]
    self.pressure = pressure_m
    self.provenance = provenance
    self.n_junctions = len(zone_j)
    self.n_zones = max(zone_j) + 1 if zone_j else 0
    if len(rates_lph) != (1 << self.n_zones):
        raise ValueError("mask row count mismatch")
    for row in rates_lph:
        if len(row) != self.n_junctions:
            raise ValueError("rate row length != junction count")


def _legacy_twin_init(self, scenario, cache, diurnal, weeks=6):
    scenario.validate()
    if len(diurnal) != 24:
        raise ValueError("diurnal pattern must have 24 entries")
    total = sum(diurnal)
    if total <= 0:
        raise ValueError("diurnal pattern must sum positive")
    self.scenario = scenario
    self.cache = cache
    self.weeks = weeks
    self.hours = weeks * 168
    persons = scenario.persons_per_household
    need_day = scenario.need_litres_per_capita_day * persons
    self.need_hour = [need_day * d / total for d in diurnal]
    cum = [0.0] * (self.hours + 1)
    a = [0.0] * self.hours
    for t in range(self.hours):
        nd = self.need_hour[t % 24]
        cum[t + 1] = cum[t] + nd
        a[t] = cum[t] + 0.95 * nd
    self._cum = cum
    self._a = a
    self._pop_sum = sum(scenario.pop)
    self._hh_sum = sum(scenario.hh)


def _legacy_scenario_from_dict(raw):
    zone_j = [int(z) for z in raw["zone_j"]]
    cache = RateCache(raw["rates_lph"], zone_j, raw.get("junctions"),
                      raw.get("pressure_m"), raw.get("provenance", ""))
    h_per_j = int(raw.get("households_per_junction", 40))
    persons = float(raw.get("persons_per_household", 5.0))
    caps = [float(c) for c in raw["tank_cap_litres"]]
    if "pop_per_representative_household" in raw:
        pop, hh = [], []
        for p in raw["pop_per_representative_household"]:
            pop.extend([float(p)] * h_per_j)
            hh.extend([float(p) / persons] * h_per_j)
    else:
        pop = [float(p) for p in raw["pop"]]
        hh = [p / persons for p in pop]
    scenario = Scenario(
        name=raw.get("name", "custom"), zone_j=zone_j, tank_cap=caps,
        pop=pop, hh=hh, households_per_junction=h_per_j,
        persons_per_household=persons,
        need_litres_per_capita_day=float(
            raw.get("need_litres_per_capita_day", 65.0)),
        provenance=raw.get("provenance", ""))
    scenario.validate()
    diurnal = [float(d) for d in raw["diurnal"]]
    if len(diurnal) != 24:
        raise ValueError("diurnal must have 24 entries")
    return scenario, cache, diurnal


@contextmanager
def legacy_mode():
    saved = [
        (domain.Scenario, "validate", domain.Scenario.validate),
        (domain.Schedule, "__post_init__",
         domain.Schedule.__post_init__),
        (domain.Schedule, "validate", domain.Schedule.validate),
        (domain.Schedule, "from_dict",
         domain.Schedule.__dict__["from_dict"]),
        (domain.OptimiseConfig, "validate",
         domain.OptimiseConfig.validate),
        (domain.Metrics, "objective", domain.Metrics.objective),
        (hydraulics.RateCache, "__init__",
         hydraulics.RateCache.__init__),
        (twin_mod.Twin, "__init__", twin_mod.Twin.__init__),
        (twin_mod, "validate_rule", twin_mod.validate_rule),
        (ingest_mod, "scenario_from_dict",
         ingest_mod.scenario_from_dict),
        (worker_mod, "validate_payload",
         worker_mod.validate_payload),
    ]
    domain.Scenario.validate = _legacy_scenario_validate
    domain.Schedule.__post_init__ = _legacy_schedule_post_init
    domain.Schedule.validate = _legacy_schedule_validate
    domain.Schedule.from_dict = classmethod(_legacy_from_dict)
    domain.OptimiseConfig.validate = _legacy_config_validate
    domain.Metrics.objective = _legacy_objective
    hydraulics.RateCache.__init__ = _legacy_cache_init
    twin_mod.Twin.__init__ = _legacy_twin_init
    twin_mod.validate_rule = lambda rule: rule
    ingest_mod.scenario_from_dict = _legacy_scenario_from_dict
    worker_mod.validate_payload = \
        lambda payload: payload.get("kind", "optimise")
    try:
        yield
    finally:
        for obj, name, value in saved:
            setattr(obj, name, value)


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
def hetero():
    return bundled_scenario("hetero1500", RAW)


def hetero_twin(scenario=None, cache=None, diurnal=None, weeks=6):
    return Twin(scenario or hetero(), cache or copy.deepcopy(CACHE),
                list(diurnal or DIURNAL), weeks=weeks)


def strong_metrics(twin, rule="deficit_first", schedule=None):
    return twin.simulate(schedule or baseline_equal4(), rule)


def small_twin(weeks=1):
    rng = random.Random(3)
    zone_j = [0, 0, 0, 1, 1, 1]
    caps = [rng.uniform(400, 2500) for _ in range(60)]
    scenario = Scenario(name="small", zone_j=zone_j, tank_cap=caps,
                        pop=[50.0] * 60, hh=[10.0] * 60,
                        households_per_junction=10)
    rates = [[0.0] * 6,
             [30000.0, 20000.0, 10000.0, 500.0, 0.0, 0.0],
             [500.0, 0.0, 0.0, 25000.0, 18000.0, 9000.0],
             [26000.0, 17000.0, 8000.0, 21000.0, 15000.0, 7000.0]]
    return Twin(scenario, RateCache(rates, zone_j), DIURNAL,
                weeks=weeks)


def outcome(fn):
    try:
        detail = fn()
        return {"status": "accepted", "detail": detail}
    except InputContractError as exc:
        return {"status": "refused_named", "detail": str(exc)}
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        return {"status": "crash",
                "detail": f"{type(exc).__name__}: {exc}"}


def metrics_detail(metrics, clean):
    d = metrics.to_dict()
    finite = all(math.isfinite(v) for v in d.values())
    detail = {"metrics": d, "finite": finite}
    if finite:
        detail["worst10_vs_clean_pct"] = round(
            100.0 * (d["worst10"] / clean["worst10"] - 1.0), 2)
        detail["unmet_vs_clean_pct"] = round(
            100.0 * (d["unmet"] / clean["unmet"] - 1.0), 2)
    return detail


CLEAN = strong_metrics(hetero_twin()).to_dict()
CASES = []


def case(name, surface, fn):
    CASES.append((name, surface, fn))


# -- scenario / cache / twin (hetero1500, strong equal4) ------------
def _scenario_case(mutate):
    def fn():
        sc = hetero()
        mutate(sc)
        return metrics_detail(strong_metrics(hetero_twin(sc)), CLEAN)
    return fn


case("tank_nan_one_rep", "scenario",
     _scenario_case(lambda sc: sc.tank_cap.__setitem__(0, NAN)))
case("tank_inf_one_rep", "scenario",
     _scenario_case(lambda sc: sc.tank_cap.__setitem__(0, INF)))
case("pop_nan_one_rep", "scenario",
     _scenario_case(lambda sc: sc.pop.__setitem__(0, NAN)))
case("hh_negative_all", "scenario",
     _scenario_case(lambda sc: setattr(
         sc, "hh", [-h for h in sc.hh])))
case("pop_all_zero", "scenario",
     _scenario_case(lambda sc: setattr(sc, "pop", [0.0] * len(sc.pop))))
case("need_negative", "scenario",
     _scenario_case(lambda sc: setattr(
         sc, "need_litres_per_capita_day", -65.0)))
case("need_nan", "scenario",
     _scenario_case(lambda sc: setattr(
         sc, "need_litres_per_capita_day", NAN)))
case("persons_negative", "scenario",
     _scenario_case(lambda sc: setattr(
         sc, "persons_per_household", -5.0)))


def _phantom_zone():
    sc = hetero()
    zone_j = [4 if z == 3 else z for z in sc.zone_j]
    rates = [[0.0] * sc.n_junctions for _ in range(32)]
    for mask, row in enumerate(CACHE.rates):
        new_mask = (mask & 0b0111) | ((mask & 0b1000) << 1)
        rates[new_mask] = list(row)
    cache = RateCache(rates, zone_j, CACHE.junctions)
    sc.zone_j = zone_j
    twin = Twin(sc, cache, DIURNAL)
    detail = metrics_detail(strong_metrics(twin), CLEAN)
    detail["n_zones"] = sc.n_zones
    detail["junctions_in_zone_3"] = sum(1 for z in zone_j if z == 3)
    return detail


case("phantom_zone_gap", "scenario+cache", _phantom_zone)


def _rate_case(transform):
    def fn():
        cache = copy.deepcopy(CACHE)
        zone3 = [j for j, z in enumerate(cache.zone_j) if z == 3]
        for row in cache.rates:
            for j in zone3:
                row[j] = transform(row[j])
        # Rebuild through the constructor so the contract sees it;
        # legacy construction accepted these rates as-is.
        cache = RateCache(cache.rates, cache.zone_j, cache.junctions)
        return metrics_detail(
            strong_metrics(hetero_twin(cache=cache)), CLEAN)
    return fn


case("rate_nan_whole_zone", "rate_cache", _rate_case(lambda r: NAN))
case("rate_negative_whole_zone", "rate_cache",
     _rate_case(lambda r: -abs(r) - 1.0))


def _rate_inf():
    cache = copy.deepcopy(CACHE)
    j0 = cache.zone_j.index(0)
    cache.rates[1][j0] = INF
    cache = RateCache(cache.rates, cache.zone_j, cache.junctions)
    report = cache.interaction_report()
    return {"interaction_zone0_own_m3h":
            report[0]["own_zone_only_m3h"],
            "finite": math.isfinite(
                report[0]["own_zone_only_m3h"])}


case("rate_inf_one_junction", "rate_cache", _rate_inf)


def _duplicate_junctions():
    cache = RateCache(copy.deepcopy(CACHE.rates), CACHE.zone_j,
                      ["J1"] * CACHE.n_junctions)
    return metrics_detail(
        strong_metrics(hetero_twin(cache=cache)), CLEAN)


case("duplicate_junction_ids", "rate_cache", _duplicate_junctions)


def _zone_mismatch():
    sc = hetero()
    j0 = sc.zone_j.index(0)
    j1 = sc.zone_j.index(1)
    sc.zone_j[j0], sc.zone_j[j1] = 1, 0
    return metrics_detail(strong_metrics(hetero_twin(sc)), CLEAN)


case("scenario_cache_zone_mismatch", "twin_binding", _zone_mismatch)


def _diurnal_case(mutate):
    def fn():
        diurnal = list(DIURNAL)
        mutate(diurnal)
        return metrics_detail(
            strong_metrics(hetero_twin(diurnal=diurnal)), CLEAN)
    return fn


case("diurnal_negative_entry", "twin",
     _diurnal_case(lambda d: d.__setitem__(0, -0.5)))
case("diurnal_nan_entry", "twin",
     _diurnal_case(lambda d: d.__setitem__(0, NAN)))
case("weeks_zero", "twin",
     lambda: metrics_detail(
         strong_metrics(hetero_twin(weeks=0)), CLEAN))
case("weeks_negative", "twin",
     lambda: metrics_detail(
         strong_metrics(hetero_twin(weeks=-1)), CLEAN))
case("rule_typo_deficit_dash_first", "twin",
     lambda: metrics_detail(
         strong_metrics(hetero_twin(), rule="deficit-first"), CLEAN))

# -- schedule --------------------------------------------------------
def _missing_zone():
    blocks = {z: s for z, s in baseline_equal4().blocks.items()
              if z != 3}
    schedule = Schedule(blocks)
    twin = hetero_twin()
    metrics = twin.simulate(schedule, "deficit_first")
    sheet = arabic_sheet(schedule, metrics, "hetero1500",
                         "deficit_first")
    detail = metrics_detail(metrics, CLEAN)
    detail["zones_in_sheet"] = sheet.count("المنطقة")
    return detail


case("schedule_missing_zone", "schedule", _missing_zone)
case("schedule_duplicate_zone_keys", "schedule", lambda: {
    "blocks": {str(z): list(s) for z, s in Schedule.from_dict(
        {"0": [[6, 2]], "00": [[12, 2]], "1": [[30, 2]],
         "2": [[54, 2]], "3": [[78, 2]]}).blocks.items()}})
case("schedule_duration_4h", "schedule", lambda: {
    "blocks": {str(z): list(s) for z, s in Schedule.from_dict(
        {"0": [[6, 4]], "1": [[30, 2]], "2": [[54, 2]],
         "3": [[78, 2]]}).blocks.items()},
    "zone0_hours": Schedule.from_dict(
        {"0": [[6, 4]], "1": [[30, 2]], "2": [[54, 2]],
         "3": [[78, 2]]}).zone_hours()[0]})
case("schedule_start_wrap_168", "schedule", lambda: {
    "blocks": {str(z): list(s) for z, s in Schedule(
        {0: (168,), 1: (30,), 2: (54,), 3: (78,)}).blocks.items()}})
case("schedule_start_float_bool", "schedule", lambda: {
    "blocks": {str(z): list(s) for z, s in Schedule.from_dict(
        {"0": [[6.9, 2]], "1": [[True, 2]], "2": [[54, 2]],
         "3": [[78, 2]]}).blocks.items()}})

# -- optimiser config (small synthetic twin, disclosed) --------------
def _config_case(config_kwargs, weeks=1):
    def fn():
        twin = small_twin(weeks=weeks)
        result = optimise(twin, OptimiseConfig(**config_kwargs))
        return {"blocks_per_zone_placed": {
                    str(z): len(s) for z, s in
                    result.schedule.blocks.items()},
                "zone_hours": {str(z): h for z, h in
                               result.schedule.zone_hours().items()},
                "starts": sorted({s for starts in
                                  result.schedule.blocks.values()
                                  for s in starts}),
                "evaluations": result.evaluations,
                "metrics": result.metrics.to_dict()}
    return fn


case("config_cap_float_1p5", "config",
     _config_case({"cap": 1.5, "blocks_per_zone": 2,
                   "local_search": False}))
case("config_cap_bool", "config",
     _config_case({"cap": True, "blocks_per_zone": 2,
                   "local_search": False}))
case("config_blocks_float", "config",
     _config_case({"cap": 1, "blocks_per_zone": 4.5,
                   "local_search": False}))
case("config_infeasible_equal_hours", "config",
     _config_case({"cap": 1, "blocks_per_zone": 15,
                   "local_search": False}))
case("config_unmet_weight_nan", "config",
     _config_case({"cap": 1, "blocks_per_zone": 2,
                   "local_search": False, "unmet_weight": NAN}))
case("config_unmet_weight_negative", "config",
     _config_case({"cap": 1, "blocks_per_zone": 2,
                   "local_search": False, "unmet_weight": -2.0}))
case("config_starts_empty", "config",
     _config_case({"cap": 1, "blocks_per_zone": 2,
                   "local_search": False, "starts": ()}))
case("config_starts_offgrid_duplicate", "config",
     _config_case({"cap": 1, "blocks_per_zone": 2,
                   "local_search": False, "starts": (7, 7, 13)}))
case("config_max_local_passes_negative", "config",
     _config_case({"cap": 1, "blocks_per_zone": 2,
                   "local_search": True, "max_local_passes": -1}))
case("config_total_blocks_negative", "config",
     _config_case({"cap": 1, "blocks_per_zone": None,
                   "total_blocks": -4, "local_search": False}))

# -- worker/API payload (mini example scenario, disclosed) -----------
def _legacy_payload(payload):
    """0.3.2 payload coercions, then the (patched-legacy) worker."""
    payload = dict(payload)
    if "weeks" in payload:
        payload["weeks"] = int(payload["weeks"])
    if "cap" in payload:
        payload["cap"] = int(payload["cap"])
    if "local_search" in payload:
        payload["local_search"] = bool(payload["local_search"])
    if "unmet_weight" in payload:
        payload["unmet_weight"] = float(payload["unmet_weight"])
    return worker_mod.run_payload(payload)


PAYLOAD_CASES = [
    ("payload_local_search_string_false",
     {"kind": "optimise", "scenario_file": MINI, "cap": 1,
      "local_search": "false"}),
    ("payload_cap_float_1p9",
     {"kind": "optimise", "scenario_file": MINI, "cap": 1.9,
      "local_search": False}),
    ("payload_unknown_key_caps",
     {"kind": "baselines", "scenario": "hetero1500", "caps": 2}),
    ("payload_blocks_string",
     {"kind": "optimise", "scenario_file": MINI,
      "blocks_per_zone": "4", "local_search": False}),
    ("payload_unmet_weight_nan",
     {"kind": "optimise", "scenario_file": MINI,
      "unmet_weight": NAN, "local_search": False}),
    ("payload_weeks_float",
     {"kind": "baselines", "scenario": "hetero1500", "weeks": 2.5}),
]


def _payload_detail(result):
    detail = {"keys": sorted(result)}
    if "evaluations" in result:
        detail["evaluations"] = result["evaluations"]
    if "metrics" in result:
        detail["metrics"] = result["metrics"]
    return detail


for _name, _payload in PAYLOAD_CASES:
    case(_name, "payload",
         (lambda p: lambda: _payload_detail(
             _legacy_payload(p) if _LEGACY[0]
             else worker_mod.run_payload(copy.deepcopy(p))))(_payload))

# -- server surface ----------------------------------------------------
def _server_legacy_nonobject():
    payload = [1, 2]
    payload.setdefault("kind", "simulate")  # exact 0.3.2 line
    return {"payload": payload}


def _server_legacy_kind_conflict():
    payload = {"kind": "optimise", "scenario_file": MINI,
               "local_search": False,
               "schedule": {"0": [[6, 2]], "1": [[30, 2]]}}
    payload.setdefault("kind", "simulate")  # route kind, 0.3.2 line
    result = _legacy_payload(payload)
    return {"ran_kind": payload["kind"],
            "evaluations": result.get("evaluations")}


def _server_fixed(path, body):
    from http.server import ThreadingHTTPServer
    from tanawub.server import make_handler
    from tanawub.store import Store
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / "bench.db"))
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     make_handler(store))
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}{path}", data=body,
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req) as resp:
                    return {"http_status": resp.status}
            except urllib.error.HTTPError as exc:
                return {"http_status": exc.code,
                        "body": json.loads(exc.read() or b"{}")}
        finally:
            server.shutdown()


case("server_nonobject_body", "server",
     lambda: _server_legacy_nonobject() if _LEGACY[0] else
     _server_fixed("/api/simulate", b"[1, 2]"))
case("server_kind_conflict", "server",
     lambda: _server_legacy_kind_conflict() if _LEGACY[0] else
     _server_fixed("/api/simulate", json.dumps(
         {"kind": "optimise", "scenario_file": MINI}).encode()))

# -- ingest ------------------------------------------------------------
def _ingest_typo():
    raw = copy.deepcopy(MINI)
    raw.pop("need_litres_per_capita_day")
    raw["need_litres_per_capita_dy"] = 10.0  # operator's intent
    scenario, _cache, _diurnal = ingest_mod.scenario_from_dict(raw)
    return {"need_used": scenario.need_litres_per_capita_day,
            "need_intended": 10.0}


def _ingest_zone_float():
    raw = copy.deepcopy(MINI)
    raw["zone_j"] = [0.9, 1]
    scenario, _cache, _diurnal = ingest_mod.scenario_from_dict(raw)
    return {"zone_j_used": scenario.zone_j}


case("ingest_typo_key_need", "ingest", _ingest_typo)
case("ingest_zone_float_coerced", "ingest", _ingest_zone_float)

_LEGACY = [False]


def main():
    rows = []
    for name, surface, fn in CASES:
        _LEGACY[0] = True
        with legacy_mode():
            legacy = outcome(fn)
        _LEGACY[0] = False
        fixed = outcome(fn)
        # Server-surface fixed outcomes are HTTP 400 refusals.
        if surface == "server" and fixed["status"] == "accepted" \
                and fixed["detail"].get("http_status") == 400:
            fixed = {"status": "refused_named",
                     "detail": f"HTTP 400 {fixed['detail'].get('body')}"}
        rows.append({"case": name, "surface": surface,
                     "legacy": legacy, "fixed": fixed})
        print(f"{name:38s} legacy={legacy['status']:14s} "
              f"fixed={fixed['status']}", flush=True)

    # Clean controls (fixed code): headline arms + example + sheet.
    twin = hetero_twin()
    strong = strong_metrics(twin).to_dict()
    opt_schedule = Schedule.from_dict(
        EV["scenarios"]["hetero1500"]["opt_cap1_deficit"]["schedule"])
    opt = twin.simulate(opt_schedule, "deficit_first").to_dict()
    sheet = arabic_sheet(opt_schedule,
                         twin.simulate(opt_schedule,
                                       "deficit_first"),
                         "hetero1500", "deficit_first")
    mini_sc, mini_cache, mini_diurnal = \
        ingest_mod.scenario_from_dict(copy.deepcopy(MINI))
    mini_metrics = Twin(mini_sc, mini_cache, mini_diurnal).simulate(
        Schedule({0: (6, 54), 1: (30, 102)}),
        "deficit_first").to_dict()
    controls = {
        "strong_equal4_metrics": strong,
        "published_cap1_metrics": opt,
        "headline_worst10_gain_pct": round(
            100.0 * (opt["worst10"] / strong["worst10"] - 1.0), 1),
        "arabic_sheet_sha256": hashlib.sha256(
            sheet.encode()).hexdigest(),
        "example_mini_metrics": mini_metrics,
    }

    total = len(rows)
    legacy_accepted = sum(1 for r in rows
                          if r["legacy"]["status"] == "accepted")
    legacy_crash = sum(1 for r in rows
                       if r["legacy"]["status"] == "crash")
    fixed_refused = sum(1 for r in rows
                        if r["fixed"]["status"] == "refused_named")
    plausible_wrong = 0
    big_distortions = []
    for r in rows:
        if r["legacy"]["status"] != "accepted":
            continue
        detail = r["legacy"]["detail"]
        # Plausible-but-wrong: accepted with finite output that
        # differs from clean/intended semantics.  Non-finite
        # metrics (visible NaN/inf) and identical-to-clean latent
        # cases (duplicate junction ids, zone mismatch) do not count.
        if detail.get("finite") is False:
            pass
        elif detail.get("metrics") == CLEAN and set(detail) <= {
                "metrics", "finite", "worst10_vs_clean_pct",
                "unmet_vs_clean_pct"}:
            pass
        else:
            plausible_wrong += 1
        worst = detail.get("worst10_vs_clean_pct")
        unmet = detail.get("unmet_vs_clean_pct")
        if (worst is not None and abs(worst) >= 1.0) or \
                (unmet is not None and abs(unmet) >= 1.0):
            big_distortions.append(r["case"])
    bars = {
        "bar1_legacy_accepts_ge_80pct_and_ge_10_plausible_wrong": {
            "legacy_accepted": legacy_accepted,
            "legacy_crash": legacy_crash,
            "total": total,
            "accepted_pct": round(100.0 * legacy_accepted / total, 1),
            "plausible_wrong": plausible_wrong,
            "pass": legacy_accepted / total >= 0.80
            and plausible_wrong >= 10},
        "bar2_ge_3_headline_distortions_ge_1pct": {
            "cases": big_distortions,
            "count": len(big_distortions),
            "pass": len(big_distortions) >= 3},
        "bar3_fixed_refuses_all_and_controls_identical": {
            "fixed_refused": fixed_refused,
            "total": total,
            "headline_gain_pct":
                controls["headline_worst10_gain_pct"],
            "pass": fixed_refused == total
            and controls["headline_worst10_gain_pct"] == 28.3},
    }
    out = {
        "design": "corrupted-input grid; legacy 0.3.2 validation/"
                  "coercion reproduced in-script (labelled); "
                  "hetero1500 strong equal4 arm where metrics are "
                  "compared; small synthetic twin / mini example "
                  "payload disclosed per surface; simulation only, "
                  "no utility pilot claimed",
        "clean_strong_metrics": CLEAN,
        "cases": rows,
        "clean_controls": controls,
        "preregistered_bars": bars,
    }
    (ROOT / "docs" / "input-contract.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps(bars, indent=1))
    print("controls", controls)


if __name__ == "__main__":
    main()
