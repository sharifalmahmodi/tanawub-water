"""Domain models for Tanawub (تناوب): intermittent water supply (IWS)
zone-rotation scheduling with heterogeneous household storage.

A *schedule* is a fixed weekly rotation: for each zone, a tuple of
2-hour block start hours within the 168-hour week.  Because the same
rotation repeats every week, households can plan around announced
water windows -- predictability is a structural property of the
representation, not a soft penalty term.

All volumes are litres, rates litres/hour, times hours of week.
"""
from __future__ import annotations

from dataclasses import dataclass, field

HOURS_PER_WEEK = 168
BLOCK_HOURS = 2
# Candidate block starts: every 6 hours (28 slots).  The 6 h grid keeps
# rotations announceable ("water at 06:00, 12:00, 18:00 or midnight")
# and matches the resolution utilities actually publish.
START_GRID = tuple(range(0, HOURS_PER_WEEK, 6))

RULE_STATUS_QUO = "status_quo"      # fill share proportional to tank size
RULE_DEFICIT_FIRST = "deficit_first"  # fill share proportional to deficit
RULES = (RULE_STATUS_QUO, RULE_DEFICIT_FIRST)


@dataclass(frozen=True)
class Metrics:
    """Weekly per-capita outcomes of one simulated rotation."""

    mean_litres_per_capita_week: float
    worst_decile_litres_per_capita_week: float
    unmet_litres_per_capita_week: float
    empty_hours_per_household_week: float

    def objective(self, unmet_weight: float = 0.5) -> float:
        """TANAWUB scalar objective: worst-decile delivery, penalised
        by unmet need.  Mean delivery is (nearly) fixed by hydraulics
        and zone-hours, so it is reported, not optimised."""
        return (self.worst_decile_litres_per_capita_week
                - unmet_weight * self.unmet_litres_per_capita_week)

    def to_dict(self) -> dict:
        return {
            "mean": round(self.mean_litres_per_capita_week, 2),
            "worst10": round(self.worst_decile_litres_per_capita_week, 2),
            "unmet": round(self.unmet_litres_per_capita_week, 2),
            "empty_h": round(self.empty_hours_per_household_week, 2),
        }


@dataclass
class Schedule:
    """Fixed weekly rotation: zone -> sorted tuple of 2 h block starts."""

    blocks: dict[int, tuple[int, ...]]

    def __post_init__(self):
        self.blocks = {int(z): tuple(sorted(int(s) % HOURS_PER_WEEK
                                           for s in starts))
                       for z, starts in self.blocks.items()}

    @property
    def zones(self) -> list[int]:
        return sorted(self.blocks)

    def zone_hours(self) -> dict[int, int]:
        return {z: BLOCK_HOURS * len(s) for z, s in self.blocks.items()}

    def mask_by_hour(self) -> list[int]:
        """Active-zone bitmask for each hour of the week."""
        mask = [0] * HOURS_PER_WEEK
        for z, starts in self.blocks.items():
            for s in starts:
                for h in range(BLOCK_HOURS):
                    mask[(s + h) % HOURS_PER_WEEK] |= 1 << z
        return mask

    def max_concurrency(self) -> int:
        return max((bin(m).count("1") for m in self.mask_by_hour()),
                   default=0)

    def validate(self, n_zones: int, cap: int | None = None) -> None:
        for z, starts in self.blocks.items():
            if not 0 <= z < n_zones:
                raise ValueError(f"zone {z} outside 0..{n_zones - 1}")
            seen: set[int] = set()
            for s in starts:
                for h in range(BLOCK_HOURS):
                    hour = (s + h) % HOURS_PER_WEEK
                    if hour in seen:
                        raise ValueError(
                            f"zone {z} blocks overlap at hour {hour}")
                    seen.add(hour)
        if cap is not None and self.max_concurrency() > cap:
            raise ValueError(
                f"schedule concurrency {self.max_concurrency()} "
                f"exceeds cap {cap}")

    def to_dict(self) -> dict:
        return {str(z): [[s, BLOCK_HOURS] for s in starts]
                for z, starts in sorted(self.blocks.items())}

    @classmethod
    def from_dict(cls, data: dict) -> "Schedule":
        blocks = {}
        for z, starts in data.items():
            blocks[int(z)] = tuple(
                int(s[0]) if isinstance(s, (list, tuple)) else int(s)
                for s in starts)
        return cls(blocks)


@dataclass
class OptimiseConfig:
    """TANAWUB search configuration.

    cap: maximum zones supplied simultaneously (1 = strictest, one
        zone at a time; the headline regime, see ADR 0002).
    rule: household filling rule the schedule is optimised under.
        ``status_quo`` is the no-new-hardware, schedule-only mode.
    blocks_per_zone: equal zone-hours floor/ceiling (fairness guard).
        ``None`` removes it (unequal-hours ablation) subject to
        ``max_blocks_per_zone`` and ``total_blocks``.
    local_search: single-block relocation passes after greedy.
    unmet_weight: lambda in worst10 - lambda * unmet.
    """

    cap: int = 1
    rule: str = RULE_DEFICIT_FIRST
    blocks_per_zone: int | None = 4
    max_blocks_per_zone: int = 6
    total_blocks: int | None = None
    local_search: bool = True
    max_local_passes: int = 4
    unmet_weight: float = 0.5
    starts: tuple[int, ...] = START_GRID

    def validate(self, n_zones: int) -> None:
        if self.rule not in RULES:
            raise ValueError(f"unknown filling rule {self.rule!r}")
        if not 1 <= self.cap <= n_zones:
            raise ValueError(f"cap {self.cap} outside 1..{n_zones}")
        if self.blocks_per_zone is not None and self.blocks_per_zone < 0:
            raise ValueError("blocks_per_zone must be >= 0")


@dataclass
class Scenario:
    """Household population over a zoned network.

    Households are representative units grouped contiguously by
    junction (``households_per_junction`` each); ``pop`` is the
    population each representative stands for and ``hh`` the number
    of real households it stands for (pop / persons_per_household).
    Tank capacities are per representative household, in litres.
    """

    name: str
    zone_j: list[int]                 # zone of each junction
    tank_cap: list[float]             # per representative household
    pop: list[float]                  # population per representative
    hh: list[float]                   # households per representative
    households_per_junction: int = 40
    persons_per_household: float = 5.0
    need_litres_per_capita_day: float = 65.0
    provenance: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def n_junctions(self) -> int:
        return len(self.zone_j)

    @property
    def n_zones(self) -> int:
        return max(self.zone_j) + 1 if self.zone_j else 0

    @property
    def n_households(self) -> int:
        return len(self.tank_cap)

    def validate(self) -> None:
        n = self.n_households
        if len(self.pop) != n or len(self.hh) != n:
            raise ValueError("tank_cap/pop/hh length mismatch")
        if n != self.n_junctions * self.households_per_junction:
            raise ValueError(
                "households must group evenly by junction "
                f"({n} != {self.n_junctions} x "
                f"{self.households_per_junction})")
        if any(c <= 0 for c in self.tank_cap):
            raise ValueError("tank capacities must be positive")
        if any(p < 0 for p in self.pop):
            raise ValueError("population must be non-negative")
