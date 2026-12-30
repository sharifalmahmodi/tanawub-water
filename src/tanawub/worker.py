"""Job worker: simulate / optimise / baselines as queued jobs."""
from __future__ import annotations

import json

from .analytics import equity_summary, predictability, tanker_proxy
from .domain import (MAX_WEEKS, RULE_DEFICIT_FIRST,
                     RULE_STATUS_QUO,
                     InputContractError, OptimiseConfig, Schedule,
                     require_finite_number, require_int)
from .hydraulics import bundled_scenario, load_bundled
from .ingest import scenario_from_dict
from .report import arabic_sheet
from .tanawub import (DEFAULT_CHURN_PENALTY, baseline_equal2,
                     baseline_equal4, optimise, optimise_guarded,
                     optimise_stable)
from .twin import Twin


_COMMON_KEYS = {"kind", "scenario", "scenario_file", "weeks"}
_KIND_KEYS = {
    "baselines": set(),
    "simulate": {"schedule", "rule"},
    "optimise": {"cap", "rule", "blocks_per_zone", "local_search",
                 "unmet_weight", "previous_schedule",
                 "churn_penalty"},
}


def validate_payload(payload) -> str:
    """Strict job-payload contract (0.4.0): unknown/typo keys,
    mistyped values and silent coercions (int truncation,
    bool("false")) are refused by name.  Returns the job kind."""
    if not isinstance(payload, dict):
        raise InputContractError("job payload must be a JSON object")
    kind = payload.get("kind", "optimise")
    if kind not in _KIND_KEYS:
        raise InputContractError(f"unknown job kind {kind!r}")
    unknown = sorted(set(payload) - _COMMON_KEYS - _KIND_KEYS[kind])
    if unknown:
        raise InputContractError(
            f"unknown payload key(s) {unknown} for kind {kind!r}: "
            "a typo key would silently fall back to defaults")
    if "weeks" in payload:
        require_int(payload["weeks"], "weeks")
        if payload["weeks"] < 1:
            raise InputContractError("weeks must be >= 1")
        if payload["weeks"] > MAX_WEEKS:
            raise InputContractError(
                f"weeks {payload['weeks']} exceeds the "
                f"{MAX_WEEKS}-week resource envelope (one year "
                "of weekly rotation; refusing before any twin "
                "allocation)")
    if "scenario" in payload \
            and not isinstance(payload["scenario"], str):
        raise InputContractError("scenario must be a string name")
    if "scenario_file" in payload \
            and not isinstance(payload["scenario_file"], dict):
        raise InputContractError(
            "scenario_file must be a scenario object")
    if kind == "simulate" and "schedule" not in payload:
        raise InputContractError(
            "simulate payload requires a schedule")
    if kind == "optimise":
        if "cap" in payload:
            require_int(payload["cap"], "cap")
        if "blocks_per_zone" in payload \
                and payload["blocks_per_zone"] is not None:
            require_int(payload["blocks_per_zone"],
                        "blocks_per_zone")
        if "local_search" in payload \
                and not isinstance(payload["local_search"], bool):
            raise InputContractError(
                "local_search must be a boolean, got "
                f"{payload['local_search']!r} (the string \"false\" "
                "is truthy and would silently enable it)")
        if "unmet_weight" in payload:
            if require_finite_number(payload["unmet_weight"],
                                     "unmet_weight") < 0:
                raise InputContractError("unmet_weight must be >= 0")
        if "previous_schedule" in payload \
                and not isinstance(payload["previous_schedule"], dict):
            raise InputContractError(
                "previous_schedule must be a schedule object "
                "zone -> block list")
        if "churn_penalty" in payload:
            if require_finite_number(payload["churn_penalty"],
                                     "churn_penalty") < 0:
                raise InputContractError(
                    "churn_penalty must be >= 0 (a negative penalty "
                    "rewards rewriting the announced rotation)")
            if "previous_schedule" not in payload:
                raise InputContractError(
                    "churn_penalty without previous_schedule would "
                    "be silently ignored; pass the announced "
                    "schedule to re-optimise stably from")
    return kind


def twin_from_payload(payload: dict) -> Twin:
    weeks = payload.get("weeks", 6)
    if "scenario_file" in payload:
        scenario, cache, diurnal = scenario_from_dict(
            payload["scenario_file"])
    else:
        cache, diurnal, raw = load_bundled()
        scenario = bundled_scenario(
            payload.get("scenario", "hetero1500"), raw)
    return Twin(scenario, cache, diurnal, weeks=weeks)


def run_payload(payload: dict) -> dict:
    kind = validate_payload(payload)
    twin = twin_from_payload(payload)
    population = sum(twin.scenario.pop)
    if kind == "baselines":
        out = {}
        for label, schedule, rule in [
                ("baseline_equal2_statusquo", baseline_equal2(),
                 RULE_STATUS_QUO),
                ("strong_equal4_deficit", baseline_equal4(),
                 RULE_DEFICIT_FIRST)]:
            metrics, detail = twin.simulate(schedule, rule, detail=True)
            out[label] = {
                "schedule": schedule.to_dict(),
                "metrics": metrics.to_dict(),
                "equity": equity_summary(
                    detail["litres_per_capita_week"], twin.scenario.pop),
                "tanker_proxy": tanker_proxy(
                    metrics.unmet_litres_per_capita_week, population),
            }
        return {"scenario": twin.scenario.name, "baselines": out}
    if kind == "simulate":
        schedule = Schedule.from_dict(payload["schedule"])
        rule = payload.get("rule", RULE_DEFICIT_FIRST)
        metrics, detail = twin.simulate(schedule, rule, detail=True)
        return {
            "scenario": twin.scenario.name, "rule": rule,
            "schedule": schedule.to_dict(),
            "metrics": metrics.to_dict(),
            "equity": equity_summary(
                detail["litres_per_capita_week"], twin.scenario.pop),
            "predictability": predictability(schedule),
            "tanker_proxy": tanker_proxy(
                metrics.unmet_litres_per_capita_week, population),
            "arabic_sheet": arabic_sheet(
                schedule, metrics, twin.scenario.name, rule),
        }
    if kind == "optimise":
        config = OptimiseConfig(
            cap=payload.get("cap", 1),
            rule=payload.get("rule", RULE_DEFICIT_FIRST),
            blocks_per_zone=payload.get("blocks_per_zone", 4),
            local_search=payload.get("local_search", True),
            unmet_weight=payload.get("unmet_weight", 0.5))
        if "previous_schedule" in payload:
            result = optimise_stable(
                twin,
                Schedule.from_dict(payload["previous_schedule"]),
                churn_penalty=payload.get("churn_penalty",
                                          DEFAULT_CHURN_PENALTY),
                config=config)
        else:
            result = optimise_guarded(twin, config) if config.blocks_per_zone == 4 else optimise(twin, config)
        metrics, detail = twin.simulate(
            result.schedule, config.rule, detail=True)
        out = result.to_dict()
        out.update({
            "scenario": twin.scenario.name,
            "equity": equity_summary(
                detail["litres_per_capita_week"], twin.scenario.pop),
            "predictability": predictability(result.schedule),
            "tanker_proxy": tanker_proxy(
                metrics.unmet_litres_per_capita_week, population),
            "arabic_sheet": arabic_sheet(
                result.schedule, metrics, twin.scenario.name,
                config.rule),
        })
        return out
    raise ValueError(f"unknown job kind {kind!r}")


def process_one(store, job_id: int) -> dict:
    """Execute a queued job at most once (0.5.0).

    Before 0.5.0 calling this on a done job silently re-executed it
    and overwrote the recorded result.  Now a done job returns its
    recorded result, a failed job re-raises its recorded error, and
    the queued->running claim is atomic so concurrent callers cannot
    both execute.  A job still running elsewhere is waited on
    briefly, then reported rather than duplicated.
    """
    import time as _time
    job = store.job(job_id)
    if not job:
        raise KeyError(f"job {job_id} not found")
    if job["status"] in ("done", "failed"):
        recorded = json.loads(job["result"] or "{}")
        if job["status"] == "done":
            return recorded
        raise ValueError(recorded.get(
            "error", f"job {job_id} previously failed"))
    if not store.claim_job(job_id):
        for _ in range(600):  # up to ~60 s for the winner
            _time.sleep(0.1)
            job = store.job(job_id)
            if job["status"] in ("done", "failed"):
                return process_one(store, job_id)
        raise ValueError(
            f"job {job_id} is still running elsewhere; "
            "not duplicating it")
    job = store.job(job_id)
    payload = json.loads(job["payload"])
    payload.setdefault("kind", job["kind"])
    try:
        result = run_payload(payload)
        store.finish_job(job_id, result, "done")
        store.audit("job.done", f"id={job_id} kind={job['kind']}")
        return result
    except Exception as exc:  # surfaced in job row, never swallowed
        store.finish_job(job_id, {"error": str(exc)}, "failed")
        store.audit("job.failed", f"id={job_id} error={exc}")
        raise
