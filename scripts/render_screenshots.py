"""Render docs/screenshots/*.png from real evaluation output.

These are PIL renderings of numbers/text produced by
scripts/evaluate.py and the Arabic sheet generator — labelled as
such in the README; they are not a fake UI.  Requires Pillow with
RAQM for correct Arabic shaping (rendering only, not a runtime
dependency).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw, ImageFont

from tanawub.domain import Metrics, Schedule
from tanawub.report import arabic_sheet

FONT_DIR = Path("/usr/share/fonts/truetype/noto")
TEAL = (14, 110, 140)
TEAL_DARK = (10, 84, 107)
GREY = (138, 160, 166)
BG = (238, 245, 247)
INK = (15, 36, 48)


def font(name: str, size: int):
    return ImageFont.truetype(str(FONT_DIR / name), size,
                              layout_engine=ImageFont.Layout.RAQM)


def header(draw, title, subtitle, width):
    draw.rectangle([0, 0, width, 118], fill=TEAL_DARK)
    draw.text((40, 26), title, font=font("NotoSans-Bold.ttf", 34),
              fill=(255, 255, 255))
    draw.text((40, 74), subtitle, font=font("NotoSans-Regular.ttf", 21),
              fill=(205, 232, 240))


def bars(path, title, subtitle, rows, footer, highlight=(0,)):
    width, row_h = 1280, 78
    height = 118 + 50 + row_h * len(rows) + 90
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    header(draw, title, subtitle, width)
    max_v = max(v for _label, v in rows)
    y = 168
    for i, (label, value) in enumerate(rows):
        draw.text((40, y + 4), label,
                  font=font("NotoSans-Bold.ttf", 24), fill=INK)
        bar_w = int(560 * value / max_v)
        color = TEAL if i in highlight else GREY
        draw.rectangle([430, y, 430 + bar_w, y + 34], fill=color)
        draw.text((442 + bar_w, y + 3), f"{value:,.0f}",
                  font=font("NotoSans-Regular.ttf", 24), fill=INK)
        y += row_h
    draw.text((40, height - 52), footer,
              font=font("NotoSans-Regular.ttf", 18),
              fill=(90, 110, 118))
    img.save(path)
    print("wrote", path)


def main() -> None:
    ev = json.loads((ROOT / "docs" / "evaluation.json")
                    .read_text(encoding="utf-8"))
    sc = ev["scenarios"]
    out = ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    h = sc["hetero1500"]
    bars(out / "01-tanawub-vs-baselines.png",
         "TANAWUB vs baselines — worst-decile delivery",
         "Net3 benchmark, hetero tanks 1500 L · litres/capita/week, "
         "higher is better · equal 8 zone-hours",
         [("TANAWUB cap-1 + deficit-first",
           h["opt_cap1_deficit"]["metrics"]["worst10"]),
          ("strong equal4 + deficit-first",
           h["strong_equal4_deficit"]["metrics"]["worst10"]),
          ("TANAWUB schedule-only",
           h["opt_cap1_statusquo_schedule_only"]["metrics"]["worst10"]),
          ("status-quo equal2 rotation",
           h["baseline_equal2_statusquo"]["metrics"]["worst10"])],
         "Source: docs/evaluation.json (scripts/evaluate.py) · "
         "simulation, benchmark network, modelled households")

    rows = []
    for name in ("hetero1500", "uniform1500", "hetero1000"):
        rows.append((f"{name} TANAWUB cap-1",
                      sc[name]["opt_cap1_deficit"]["metrics"]["worst10"]))
        rows.append((f"{name} strong baseline",
                      sc[name]["strong_equal4_deficit"]["metrics"]
                      ["worst10"]))
    bars(out / "02-scenarios-worst-decile.png",
         "Worst decile across tank scenarios",
         "litres/capita/week · uniform tanks: worst decile already at "
         "the mean, gain is in unmet need",
         rows,
         "Source: docs/evaluation.json · seed sensitivity in "
         "docs/benchmarks.md",
         highlight=(0, 2, 4))

    schedule = Schedule.from_dict(h["opt_cap1_deficit"]["schedule"])
    m = h["opt_cap1_deficit"]["metrics"]
    sheet = arabic_sheet(
        schedule,
        Metrics(m["mean"], m["worst10"], m["unmet"], m["empty_h"]),
        "خزانات غير متجانسة 1500 لتر", "deficit_first")
    lines = sheet.split("\n")
    width, height = 1280, 118 + 46 * len(lines) + 70
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    header(draw, "Arabic rotation sheet — real generated output",
           "tanawub optimise --arabic-sheet · fixed weekly rotation, "
           "announce as-is", width)
    y = 150
    for i, line in enumerate(lines):
        f = font("NotoKufiArabic-Bold.ttf" if i == 0
                 else "NotoSansArabic-Regular.ttf", 30 if i == 0 else 25)
        draw.text((width - 40, y), line, font=f, fill=INK, anchor="ra")
        y += 46
    draw.text((40, height - 46),
              "Rendered from arabic_sheet() output on the evaluated "
              "cap-1 rotation · simulation disclaimer on the sheet",
              font=font("NotoSans-Regular.ttf", 18),
              fill=(90, 110, 118))
    img.save(out / "03-arabic-rotation-sheet.png")
    print("wrote", out / "03-arabic-rotation-sheet.png")

    stability_path = ROOT / "docs" / "stability.json"
    if stability_path.exists():
        stab = json.loads(stability_path.read_text(encoding="utf-8"))
        if stab.get("complete"):
            agg = stab["aggregates_transition_weeks"]
            width, height = 1280, 760
            img = Image.new("RGB", (width, height), BG)
            draw = ImageDraw.Draw(img)
            header(draw,
                   "Schedule churn: re-optimising rewrites the "
                   "announced rotation",
                   "need drift 65 -> 72 -> 80 -> 58 -> 50 L/capita/day"
                   " · hetero1500, cap 1 · objective / blocks moved",
                   width)
            cols = [40, 300, 610, 920]
            y = 150
            for x, label in zip(cols, ["week (need)", "fixed announced",
                                       "re-optimise from scratch",
                                       "stability-aware (0.7.0)"]):
                draw.text((x, y), label,
                          font=font("NotoSans-Bold.ttf", 22), fill=INK)
            y += 52
            for week in stab["weeks"]:
                draw.text((cols[0], y),
                          f"week {week['week']} ({week['need']})",
                          font=font("NotoSans-Regular.ttf", 23),
                          fill=INK)
                for x, arm in zip(cols[1:], ("fixed", "scratch",
                                              "stable")):
                    row = week["arms"][arm]
                    draw.text(
                        (x, y),
                        f"obj {row['objective']:.1f} · moved "
                        f"{row['changed_blocks']}/16",
                        font=font("NotoSans-Regular.ttf", 23),
                        fill=TEAL_DARK if arm == "stable" else INK)
                y += 48
            y += 16
            lines = [
                f"Transition weeks: scratch moved "
                f"{agg['scratch']['total_changed_blocks']} announced "
                f"blocks total (mean "
                f"{agg['scratch']['mean_changed_blocks_per_transition']}"
                f"/16 per week); stable moved "
                f"{agg['stable']['total_changed_blocks']} (mean "
                f"{agg['stable']['mean_changed_blocks_per_transition']}"
                f"/16).",
                f"Mean objective fixed "
                f"{agg['fixed']['mean_objective']} · scratch "
                f"{agg['scratch']['mean_objective']} · stable "
                f"{agg['stable']['mean_objective']} — stable retains "
                f"{stab['verdict']['stable_retained_fraction_of_scratch_gain'] * 100:.1f}%"
                f" of scratch's gain over fixed.",
                f"Mean worst-decile fixed {agg['fixed']['mean_worst10']}"
                f" · scratch {agg['scratch']['mean_worst10']} · stable "
                f"{agg['stable']['mean_worst10']} L/capita/week; mean "
                f"unmet {agg['fixed']['mean_unmet']} / "
                f"{agg['scratch']['mean_unmet']} / "
                f"{agg['stable']['mean_unmet']}.",
            ]
            for line in lines:
                draw.text((40, y), line,
                          font=font("NotoSans-Regular.ttf", 21),
                          fill=INK)
                y += 40
            draw.text((40, height - 52),
                      "Source: docs/stability.json "
                      "(scripts/stability_benchmark.py, pre-registered)"
                      " · simulation, benchmark network, modelled "
                      "households",
                      font=font("NotoSans-Regular.ttf", 18),
                      fill=(90, 110, 118))
            img.save(out / "10-stability-churn.png")
            print("wrote", out / "10-stability-churn.png")

    gate_path = ROOT / "docs" / "gate-integrity.json"
    if gate_path.exists():
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
        if gate["verdict"]["fix_passes"]:
            width, height = 1280, 980
            img = Image.new("RGB", (width, height), BG)
            draw = ImageDraw.Draw(img)
            header(draw,
                   "Equity gate: corrupted metrics disarmed it",
                   "12-case corrupted-candidate grid vs strong "
                   "baseline · legacy 0.7.0 reproduced, fixed live",
                   width)
            cols = [40, 420, 760]
            y = 150
            for x, label in zip(cols, ["corrupted candidate",
                                       "legacy gate (0.7.0)",
                                       "fixed (0.8.0)"]):
                draw.text((x, y), label,
                          font=font("NotoSans-Bold.ttf", 22), fill=INK)
            y += 50
            for row in gate["corrupted_candidate_grid"]:
                draw.text((cols[0], y), row["case"],
                          font=font("NotoSans-Regular.ttf", 22),
                          fill=INK)
                draw.text((cols[1], y), row["legacy_gate"],
                          font=font("NotoSans-Regular.ttf", 22),
                          fill=INK)
                draw.text((cols[2], y),
                          "refused by name (construction + gate)",
                          font=font("NotoSans-Regular.ttf", 22),
                          fill=TEAL_DARK)
                y += 40
            y += 14
            lines = [
                f"Legacy passed {gate['legacy_passed_count']}/"
                f"{gate['grid_size']} corrupted candidates and "
                f"crashed on {gate['legacy_crashed_count']}; fixed "
                f"refuses {gate['fixed_refused_count']}/"
                f"{gate['grid_size']} by name.",
                "Overflow (need 1e308): legacy unmet/objective NaN, "
                "gate PASS vs itself -> fixed refuses by name.",
                "Zero baseline: legacy +inf (invalid JSON Infinity) "
                "-> fixed null, strict JSON, unmet rise still FAILs.",
                "Control unchanged: strong baseline worst10 "
                f"{gate['controls']['bundled_strong_rounded_metrics']['worst10']}"
                " L/capita/week; valid verdicts identical.",
            ]
            for line in lines:
                draw.text((40, y), line,
                          font=font("NotoSans-Regular.ttf", 21),
                          fill=INK)
                y += 40
            draw.text((40, height - 52),
                      "Source: docs/gate-integrity.json "
                      "(scripts/gate_integrity_benchmark.py, "
                      "pre-registered) · simulation, benchmark "
                      "network, modelled households",
                      font=font("NotoSans-Regular.ttf", 18),
                      fill=(90, 110, 118))
            img.save(out / "11-gate-integrity.png")
            print("wrote", out / "11-gate-integrity.png")

    envelope_path = ROOT / "docs" / "resource-envelope.json"
    if envelope_path.exists():
        env = json.loads(envelope_path.read_text(encoding="utf-8"))
        if env["verdict"]["fix_passes"]:
            width, height = 1280, 980
            img = Image.new("RGB", (width, height), BG)
            draw = ImageDraw.Draw(img)
            header(draw,
                   "Resource envelope: small integers, unbounded "
                   "allocation",
                   "Agent-drawn PIL rendering of real benchmark "
                   "output · legacy 0.8.0 measured live, fixed "
                   "(0.9.0) live",
                   width)
            cols = [40, 700]
            y = 150
            for x, label in zip(cols, ["amplification case",
                                       "fixed (0.9.0)"]):
                draw.text((x, y), label,
                          font=font("NotoSans-Bold.ttf", 22), fill=INK)
            y += 50
            for row in env["fixed_grid"]:
                draw.text((cols[0], y), row["case"],
                          font=font("NotoSans-Regular.ttf", 21),
                          fill=INK)
                draw.text((cols[1], y),
                          "refused by name, < 1 s, bounded message",
                          font=font("NotoSans-Regular.ttf", 21),
                          fill=TEAL_DARK)
                y += 38
            y += 14
            legacy = env["legacy_live_0_8_0"]
            lines = [
                "Legacy 0.8.0: Twin weeks=20,000 peak RSS "
                f"{legacy['twin_weeks_20000_peak_rss_mb']} MB at "
                "construction; weeks=1,000,000 needs "
                f"{env['legacy_amplification_analytic']['weeks_1000000_two_list_pointer_gb']}"
                " GB of list pointers.",
                "Legacy zone_j=[0,5,000,000]: "
                f"{legacy['zone_j_0_5000000_seconds']} s, peak RSS "
                f"{legacy['zone_j_0_5000000_peak_rss_mb']} MB, "
                "multi-megabyte error message.",
                f"Fixed refuses {env['fixed_refused_count']}/"
                f"{env['grid_size']} by name; boundary weeks=52 / "
                "16 zones / zone 15 accepted.",
                "Control unchanged: strong baseline worst10 "
                f"{env['controls']['bundled_strong_rounded_metrics']['worst10']}"
                " L/capita/week.",
            ]
            for line in lines:
                draw.text((40, y), line,
                          font=font("NotoSans-Regular.ttf", 20),
                          fill=INK)
                y += 38
            draw.text((40, height - 52),
                      "Source: docs/resource-envelope.json "
                      "(pre-registered benchmark) · simulation, "
                      "benchmark network",
                      font=font("NotoSans-Regular.ttf", 18),
                      fill=(90, 110, 118))
            img.save(out / "12-resource-envelope.png")
            print("wrote", out / "12-resource-envelope.png")



if __name__ == "__main__":
    main()
