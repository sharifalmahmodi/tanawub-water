"""Tanawub CLI: baselines / simulate / optimise / serve."""
from __future__ import annotations

import argparse
import json
import sys

from .domain import (RULES, InputContractError, OptimiseConfig,
                     Schedule)
from .hydraulics import bundled_scenario, bundled_scenario_names, load_bundled
from .gate import compare_metrics
from .ingest import load_scenario_file
from .report import arabic_sheet, english_summary
from .store import Store
from .tanawub import (DEFAULT_CHURN_PENALTY, baseline_equal2,
                     baseline_equal4, optimise, optimise_guarded,
                     optimise_stable)
from .twin import Twin


def _twin(args) -> Twin:
    if getattr(args, "scenario_file", None):
        scenario, cache, diurnal = load_scenario_file(args.scenario_file)
    else:
        cache, diurnal, raw = load_bundled()
        scenario = bundled_scenario(args.scenario, raw)
    return Twin(scenario, cache, diurnal, weeks=args.weeks)


def main(argv=None) -> None:
    """CLI entry: contract/usage failures are named errors with
    exit code 2, not tracebacks (0.4.0)."""
    try:
        _main(argv)
    except (InputContractError, KeyError, FileNotFoundError,
            json.JSONDecodeError) as exc:
        print(f"tanawub: error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None


def _main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        prog="tanawub",
        description="Tanawub: intermittent water supply zone-rotation "
                    "scheduling (TANAWUB algorithm)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--scenario", default="hetero1500",
                       help="bundled scenario name")
        p.add_argument("--scenario-file",
                       help="custom scenario JSON (see examples/)")
        p.add_argument("--weeks", type=int, default=6)

    p = sub.add_parser("scenarios", help="list bundled scenarios")
    p = sub.add_parser("baselines", help="status-quo vs strong baseline")
    common(p)
    p = sub.add_parser("simulate", help="simulate a schedule JSON file")
    common(p)
    p.add_argument("--schedule", required=True)
    p.add_argument("--rule", choices=RULES, default="deficit_first")
    p.add_argument("--arabic-sheet", action="store_true")
    p = sub.add_parser("optimise", help="run TANAWUB (minutes at full "
                                        "benchmark size; --fast = greedy "
                                        "only)")
    common(p)
    p.add_argument("--cap", type=int, default=1)
    p.add_argument("--rule", choices=RULES, default="deficit_first")
    p.add_argument("--blocks-per-zone", type=int, default=4)
    p.add_argument("--fast", action="store_true",
                   help="greedy only, no local search")
    p.add_argument("--previous-schedule",
                   help="announced schedule JSON to re-optimise "
                        "stably from (0.7.0): announced blocks move "
                        "only when the gain beats --churn-penalty")
    p.add_argument("--churn-penalty", type=float, default=None,
                   help="objective units a moved announced block "
                        f"must earn back (default "
                        f"{DEFAULT_CHURN_PENALTY} with "
                        "--previous-schedule)")
    p.add_argument("--arabic-sheet", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("gate", help="CI equity gate: fail when a candidate "
                                    "schedule regresses the worst decile "
                                    "vs a baseline schedule (exit 1)")
    common(p)
    p.add_argument("--baseline-schedule", required=True)
    p.add_argument("--candidate-schedule", required=True)
    p.add_argument("--rule", choices=RULES, default="deficit_first")
    p.add_argument("--max-worst-drop-pct", type=float, default=2.0)
    p.add_argument("--max-unmet-increase-pct", type=float, default=2.0)
    p.add_argument("--min-worst-decile", type=float, default=None)
    p.add_argument("--format", choices=["text", "json"], default="text")
    p = sub.add_parser("backup", help="consistent SQLite backup")
    p.add_argument("--db", default="tanawub.db")
    p.add_argument("--out", required=True)
    p = sub.add_parser("restore", help="validate and restore a backup")
    p.add_argument("--db", default="tanawub.db")
    p.add_argument("--from", dest="src", required=True)
    p.add_argument("--force", action="store_true",
                   help="overwrite an existing database file")
    p = sub.add_parser("serve", help="HTTP API + Arabic console")
    p.add_argument("--db", default="tanawub.db")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8766)

    args = parser.parse_args(argv)
    if args.cmd == "scenarios":
        print("\n".join(bundled_scenario_names()))
        return
    if args.cmd == "backup":
        Store(args.db).backup(args.out)
        print(f"backup written to {args.out}")
        return
    if args.cmd == "restore":
        Store.restore(args.src, args.db, force=args.force)
        print(f"restored {args.src} -> {args.db}")
        return
    if args.cmd == "serve":
        from .server import serve
        serve(Store(args.db), args.host, args.port)
        return
    twin = _twin(args)
    if args.cmd == "gate":
        def load(path):
            with open(path, encoding="utf-8") as fh:
                return Schedule.from_dict(json.load(fh))
        verdict = compare_metrics(
            twin.simulate(load(args.baseline_schedule), args.rule),
            twin.simulate(load(args.candidate_schedule), args.rule),
            max_worst_drop_pct=args.max_worst_drop_pct,
            max_unmet_increase_pct=args.max_unmet_increase_pct,
            min_worst_decile=args.min_worst_decile)
        if args.format == "json":
            print(json.dumps(verdict, ensure_ascii=False, indent=2))
        else:
            b, c = verdict["baseline"], verdict["candidate"]
            print(f"Tanawub equity gate — scenario {twin.scenario.name}, "
                  f"rule {args.rule} (twin simulation, not field data)")
            print(f"baseline  worst10 {b['worst10']} unmet {b['unmet']} "
                  f"mean {b['mean']} L/capita/week")
            print(f"candidate worst10 {c['worst10']} unmet {c['unmet']} "
                  f"mean {c['mean']} L/capita/week")
            def pct(value):
                # None = change from a zero baseline (0.8.0):
                # percentage undefined, never +inf.
                return ("n/a (zero baseline)" if value is None
                        else f"{value:+.2f}%")
            print(f"change worst10 "
                  f"{pct(verdict['worst_decile_change_pct'])} "
                  f"unmet {pct(verdict['unmet_change_pct'])} "
                  f"mean {pct(verdict['mean_change_pct'])}")
            for violation in verdict["violations"]:
                print(f"FAIL: {violation}")
            print("gate PASS" if verdict["passed"] else "gate FAIL")
        if not verdict["passed"]:
            raise SystemExit(1)
        return
    if args.cmd == "baselines":
        for label, schedule, rule in [
                ("baseline equal2 status-quo", baseline_equal2(),
                 "status_quo"),
                ("strong equal4 deficit-first", baseline_equal4(),
                 "deficit_first")]:
            metrics = twin.simulate(schedule, rule)
            print(label)
            print(english_summary(schedule, metrics,
                                  twin.scenario.name, rule))
        return
    if args.cmd == "simulate":
        with open(args.schedule, encoding="utf-8") as fh:
            schedule = Schedule.from_dict(json.load(fh))
        metrics = twin.simulate(schedule, args.rule)
        print(english_summary(schedule, metrics, twin.scenario.name,
                              args.rule))
        if args.arabic_sheet:
            print()
            print(arabic_sheet(schedule, metrics, twin.scenario.name,
                               args.rule))
        return
    if args.cmd == "optimise":
        config = OptimiseConfig(
            cap=args.cap, rule=args.rule,
            blocks_per_zone=args.blocks_per_zone,
            local_search=not args.fast)
        if args.churn_penalty is not None \
                and not args.previous_schedule:
            raise InputContractError(
                "--churn-penalty without --previous-schedule would "
                "be silently ignored; pass the announced schedule "
                "to re-optimise stably from")
        if args.previous_schedule:
            with open(args.previous_schedule, encoding="utf-8") as fh:
                previous = Schedule.from_dict(json.load(fh))
            result = optimise_stable(
                twin, previous,
                churn_penalty=(DEFAULT_CHURN_PENALTY
                               if args.churn_penalty is None
                               else args.churn_penalty),
                config=config)
        else:
            result = optimise_guarded(twin, config) if config.blocks_per_zone == 4 else optimise(twin, config)
        if args.json:
            print(json.dumps(result.to_dict(), ensure_ascii=False,
                             indent=2))
        else:
            print(english_summary(result.schedule, result.metrics,
                                  twin.scenario.name, args.rule))
            print(f"evaluations {result.evaluations}, "
                  f"runtime {result.runtime_seconds:.1f}s, "
                  f"max concurrency {result.schedule.max_concurrency()}")
            if result.churn is not None:
                print(f"churn vs announced schedule: "
                      f"{result.churn['changed_blocks']}/"
                      f"{result.churn['total_blocks']} blocks moved "
                      f"at penalty {result.churn_penalty}")
        if args.arabic_sheet:
            print()
            print(arabic_sheet(result.schedule, result.metrics,
                               twin.scenario.name, args.rule))
        return
    parser.error(f"unknown command {args.cmd}")
    sys.exit(2)


if __name__ == "__main__":
    main()
