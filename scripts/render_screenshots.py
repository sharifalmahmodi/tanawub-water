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


if __name__ == "__main__":
    main()
