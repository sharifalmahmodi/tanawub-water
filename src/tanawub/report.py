"""Arabic rotation sheet + English summary from a real run."""
from __future__ import annotations

from .domain import Metrics, Schedule

DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة",
           "السبت", "الأحد"]
DAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _window(start: int) -> str:
    day, hour = divmod(start % 168, 24)
    return f"{DAYS_AR[day]} {hour:02d}:00-{hour + 2:02d}:00"


def arabic_sheet(schedule: Schedule, metrics: Metrics,
                 scenario_name: str = "", rule: str = "") -> str:
    rule_ar = ("تعبئة عادلة - الأفرغ أولًا" if rule == "deficit_first"
               else "تعبئة تقليدية (حسب حجم الخزان)")
    lines = [
        "تناوب جدول توزيع المياه الأسبوعي",
        f"السيناريو {scenario_name} - {rule_ar}",
        "جدول ثابت يتكرر كل أسبوع: أعلنه للسكان كما هو.",
        "",
    ]
    for z in schedule.zones:
        windows = "، ".join(_window(s) for s in schedule.blocks[z])
        hours = schedule.zone_hours()[z]
        lines.append(f"المنطقة {z + 1} - {hours} ساعة في الأسبوع - {windows}")
    lines += [
        "",
        f"متوسط التسليم {metrics.mean_litres_per_capita_week:.0f} "
        "لتر للفرد في الأسبوع",
        f"أفقر عُشر {metrics.worst_decile_litres_per_capita_week:.0f} "
        "لتر للفرد في الأسبوع",
        f"احتياج غير ملبّى {metrics.unmet_litres_per_capita_week:.0f} "
        "لتر للفرد في الأسبوع",
        f"ساعات خزان فارغ {metrics.empty_hours_per_household_week:.1f} "
        "ساعة للأسرة في الأسبوع",
        "",
        "محاكاة على شبكة مرجعية وخزانات مُنمذجة، ليست قياسًا ميدانيًا.",
    ]
    return "\n".join(lines)


def english_summary(schedule: Schedule, metrics: Metrics,
                    scenario_name: str = "", rule: str = "") -> str:
    lines = [f"Tanawub rotation — scenario {scenario_name}, rule {rule}"]
    for z in schedule.zones:
        wins = ", ".join(
            f"{DAYS_EN[s // 24]} {s % 24:02d}:00-{(s % 24) + 2:02d}:00"
            for s in schedule.blocks[z])
        lines.append(f"zone {z}: {schedule.zone_hours()[z]} h/week: {wins}")
    m = metrics.to_dict()
    lines.append(
        f"mean {m['mean']} L/cap/week, worst decile {m['worst10']}, "
        f"unmet {m['unmet']}, empty {m['empty_h']} h/household/week")
    return "\n".join(lines)
