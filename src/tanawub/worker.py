"""Job worker: simulate / optimise / baselines as queued jobs."""
from __future__ import annotations

import json

from .analytics import equity_summary, predictability, tanker_proxy
from .domain import (RULE_DEFICIT_FIRST, RULE_STATUS_QUO,
                     OptimiseConfig, Schedule)
from .hydraulics import bundled_scenario, load_bundled
from .ingest import scenario_from_dict
from .report import arabic_sheet
from .tanawub import (baseline_equal2, baseline_equal4, optimise,
                     optimise_guarded)
from .twin import Twin


def twin_from_payload(payload: dict) -> Twin:
    weeks = int(payload.get("weeks", 6))
    if "scenario_file" in payload:
        scenario, cache, diurnal = scenario_from_dict(
            payload["scenario_file"])
    else:
        cache, diurnal, raw = load_bundled()
        scenario = bundled_scenario(
            payload.get("scenario", "hetero1500"), raw)
    return Twin(scenario, cache, diurnal, weeks=weeks)


def run_payload(payload: dict) -> dict:
    twin = twin_from_payload(payload)
    kind = payload.get("kind", "optimise")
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
            cap=int(payload.get("cap", 1)),
            rule=payload.get("rule", RULE_DEFICIT_FIRST),
            blocks_per_zone=payload.get("blocks_per_zone", 4),
            local_search=bool(payload.get("local_search", True)),
            unmet_weight=float(payload.get("unmet_weight", 0.5)))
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
    job = store.job(job_id)
    if not job:
        raise KeyError(f"job {job_id} not found")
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
