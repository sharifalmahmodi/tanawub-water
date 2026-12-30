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

import math
import re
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

# Resource envelope (0.9.0): small integers must not amplify into
# unbounded allocation.  Before this, weeks had no upper bound (Twin
# allocates two prefix lists of weeks*168 floats; weeks=20,000
# measured +250 MB peak RSS at construction, weeks=1,000,000 needs
# ~2.7 GB of list pointers), zone ids were unbounded (a phantom-zone
# check built set(range(max_zone+1)) and a multi-megabyte error;
# schedule masks are 1 << zone), and ingest extended pop/hh by
# households_per_junction before checking lengths.  Bounds are
# generous vs documented use (reported horizon 6 weeks, bundled
# 4 zones) and principled: 52 weeks is a full year of weekly
# rotation; 16 zones is 65,536 subset-cache mask rows, already far
# beyond a practical rate cache (2**zones rows).
MAX_WEEKS = 52
MAX_ZONES = 16


class InputContractError(ValueError):
    """Named refusal for impossible/corrupted simulation inputs.

    Since 0.4.0 every input that determines a reported number --
    scenario, rate cache, diurnal pattern, schedule, optimiser
    config, API payload -- is contract-checked at the boundary.
    Before that, NaN/negative/mistyped values were silently accepted
    and produced plausible-but-wrong metrics or silently altered
    schedules (measured in docs/input-contract.json).  Subclasses
    ValueError so existing error handling (API 422) keeps working.
    """


def require_int(value, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InputContractError(
            f"{name} must be an integer, got {value!r}")
    return value


def require_finite_number(value, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise InputContractError(
            f"{name} must be a finite number, got {value!r}")
    return float(value)


def validate_zone_j(zone_j, name: str = "zone_j") -> int:
    """Zone id per junction: non-empty, integer, >= 0, no skipped
    (phantom) zone.  Returns the zone count."""
    if not isinstance(zone_j, (list, tuple)) or not zone_j:
        raise InputContractError(f"{name} must be a non-empty list")
    for z in zone_j:
        require_int(z, f"{name} entry")
        if z < 0:
            raise InputContractError(
                f"{name} entry must be >= 0, got {z}")
    n_zones = max(zone_j) + 1
    if n_zones > MAX_ZONES:
        raise InputContractError(
            f"{name} implies {n_zones} zones, above the "
            f"{MAX_ZONES}-zone resource envelope (the subset-rate "
            f"cache needs 2**zones mask rows; refusing before any "
            "range allocation)")
    if set(zone_j) != set(range(n_zones)):
        missing = sorted(set(range(n_zones)) - set(zone_j))
        raise InputContractError(
            f"{name} skips zone(s) {missing}: a phantom zone with no "
            "junctions would still be allocated rotation blocks")
    return n_zones


@dataclass(frozen=True)
class Metrics:
    """Weekly per-capita outcomes of one simulated rotation.

    Validated at construction (0.8.0): every field must be a finite,
    non-negative number and empty hours cannot exceed the 168-hour
    week.  Before that, NaN/inf/negative/bool/string metrics were
    accepted silently -- NaN comparisons are all False, so a
    corrupted candidate disarmed the CI equity gate, and finite-but-
    huge scenario inputs that overflow inside the twin returned
    NaN unmet/objective instead of refusing by name (measured in
    docs/gate-integrity.json).
    """

    mean_litres_per_capita_week: float
    worst_decile_litres_per_capita_week: float
    unmet_litres_per_capita_week: float
    empty_hours_per_household_week: float

    def __post_init__(self):
        self.validate()

    def validate(self) -> None:
        """Refuse physically impossible metrics by name.  Called at
        construction and again by the equity gate, so a mutated or
        bypass-constructed object cannot disarm it."""
        for name in ("mean_litres_per_capita_week",
                     "worst_decile_litres_per_capita_week",
                     "unmet_litres_per_capita_week",
                     "empty_hours_per_household_week"):
            value = require_finite_number(getattr(self, name),
                                          f"metrics {name}")
            if value < 0:
                raise InputContractError(
                    f"metrics {name} must be >= 0, got {value!r}")
        if self.empty_hours_per_household_week > HOURS_PER_WEEK:
            raise InputContractError(
                "metrics empty_hours_per_household_week must be "
                f"<= {HOURS_PER_WEEK} (hours in a week), got "
                f"{self.empty_hours_per_household_week!r}")

    def objective(self, unmet_weight: float = 0.5) -> float:
        """TANAWUB scalar objective: worst-decile delivery, penalised
        by unmet need.  Mean delivery is (nearly) fixed by hydraulics
        and zone-hours, so it is reported, not optimised."""
        weight = require_finite_number(unmet_weight, "unmet_weight")
        if weight < 0:
            raise InputContractError(
                "unmet_weight must be >= 0 (a negative weight rewards "
                "unmet need)")
        return (self.worst_decile_litres_per_capita_week
                - weight * self.unmet_litres_per_capita_week)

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
        if not isinstance(self.blocks, dict):
            raise InputContractError(
                "schedule blocks must be a dict zone -> block starts")
        cleaned: dict[int, tuple[int, ...]] = {}
        for z, starts in self.blocks.items():
            require_int(z, "schedule zone")
            if z < 0:
                raise InputContractError(
                    f"schedule zone must be >= 0, got {z}")
            if z >= MAX_ZONES:
                raise InputContractError(
                    f"schedule zone {z} is outside the "
                    f"{MAX_ZONES}-zone resource envelope (zones "
                    f"0..{MAX_ZONES - 1}; concurrency masks are "
                    "1 << zone)")
            if not isinstance(starts, (list, tuple)):
                raise InputContractError(
                    f"schedule zone {z} starts must be a list of "
                    "block start hours")
            seen_hours: set[int] = set()
            for s in starts:
                require_int(s, f"schedule zone {z} block start")
                if not 0 <= s < HOURS_PER_WEEK:
                    raise InputContractError(
                        f"schedule zone {z} block start {s} outside "
                        f"0..{HOURS_PER_WEEK - 1} (starts are not "
                        "wrapped modulo the week)")
                for h in range(BLOCK_HOURS):
                    hour = (s + h) % HOURS_PER_WEEK
                    if hour in seen_hours:
                        raise InputContractError(
                            f"zone {z} blocks overlap at hour {hour}")
                    seen_hours.add(hour)
            cleaned[z] = tuple(sorted(starts))
        self.blocks = cleaned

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
        require_int(n_zones, "n_zones")
        if n_zones < 1:
            raise InputContractError("n_zones must be >= 1")
        if n_zones > MAX_ZONES:
            raise InputContractError(
                f"n_zones {n_zones} exceeds the {MAX_ZONES}-zone "
                "resource envelope")
        present = set(self.blocks)
        expected = set(range(n_zones))
        if present != expected:
            missing = sorted(expected - present)
            extra = sorted(present - expected)
            detail = []
            if missing:
                detail.append(
                    f"missing zone(s) {missing} (a missing zone is "
                    "silently starved and omitted from the rotation "
                    "sheet; list it with an empty block list if it "
                    "really gets no water)")
            if extra:
                detail.append(
                    f"zone(s) {extra} outside 0..{n_zones - 1}")
            raise InputContractError(
                "schedule zones do not match the scenario: "
                + "; ".join(detail))
        if cap is not None:
            require_int(cap, "cap")
            if cap < 1:
                raise InputContractError("cap must be >= 1")
            if self.max_concurrency() > cap:
                raise InputContractError(
                    f"schedule concurrency {self.max_concurrency()} "
                    f"exceeds cap {cap}")

    def to_dict(self) -> dict:
        return {str(z): [[s, BLOCK_HOURS] for s in starts]
                for z, starts in sorted(self.blocks.items())}

    @classmethod
    def from_dict(cls, data: dict) -> "Schedule":
        """Strict parse of ``{zone: [[start, 2], ...]}`` (a bare
        integer start is also accepted).  Duplicate zone keys after
        conversion, non-2-hour durations and mistyped starts are
        refused by name instead of silently altering the rotation."""
        if not isinstance(data, dict):
            raise InputContractError(
                "schedule must be an object zone -> block list")
        blocks: dict[int, tuple[int, ...]] = {}
        for key, starts in data.items():
            if isinstance(key, str):
                if not re.fullmatch(r"0|[1-9][0-9]*", key):
                    raise InputContractError(
                        f"schedule zone key {key!r} is not a "
                        "canonical zone id")
                zone = int(key)
            else:
                zone = require_int(key, "schedule zone key")
            if zone in blocks:
                raise InputContractError(
                    f"duplicate schedule zone {zone}: blocks would "
                    "be silently dropped last-wins")
            if not isinstance(starts, (list, tuple)):
                raise InputContractError(
                    f"schedule zone {zone} must be a list of blocks")
            parsed = []
            for entry in starts:
                if isinstance(entry, (list, tuple)):
                    if len(entry) != 2:
                        raise InputContractError(
                            f"schedule zone {zone} block {entry!r} "
                            "must be [start, duration]")
                    start, duration = entry
                    require_int(duration,
                                f"schedule zone {zone} block duration")
                    if duration != BLOCK_HOURS:
                        raise InputContractError(
                            f"schedule zone {zone} block duration "
                            f"{duration} != {BLOCK_HOURS} h: blocks "
                            "are 2 hours; a longer session is "
                            "consecutive 2 h blocks")
                else:
                    start = entry
                parsed.append(require_int(
                    start, f"schedule zone {zone} block start"))
            blocks[zone] = tuple(parsed)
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
        require_int(n_zones, "n_zones")
        if self.rule not in RULES:
            raise InputContractError(
                f"unknown filling rule {self.rule!r}; expected one "
                f"of {RULES}")
        require_int(self.cap, "cap")
        if not 1 <= self.cap <= n_zones:
            raise InputContractError(
                f"cap {self.cap} outside 1..{n_zones}")
        if not isinstance(self.local_search, bool):
            raise InputContractError(
                f"local_search must be a boolean, got "
                f"{self.local_search!r}")
        require_int(self.max_local_passes, "max_local_passes")
        if self.max_local_passes < 0:
            raise InputContractError(
                "max_local_passes must be >= 0 (a negative value "
                "silently disables local search)")
        weight = require_finite_number(self.unmet_weight,
                                       "unmet_weight")
        if weight < 0:
            raise InputContractError(
                "unmet_weight must be >= 0 (a negative weight "
                "rewards unmet need)")
        if not isinstance(self.starts, (list, tuple)) \
                or not self.starts:
            raise InputContractError(
                "starts must be a non-empty list of candidate block "
                "starts (empty starts return an empty rotation "
                "labelled optimised)")
        for s in self.starts:
            require_int(s, "candidate start")
            if s not in START_GRID:
                raise InputContractError(
                    f"candidate start {s} is off the 6-hour "
                    "announceable grid; predictability is a "
                    "structural claim of the rotation")
        if len(set(self.starts)) != len(self.starts):
            raise InputContractError("candidate starts are duplicated")
        slots = len(self.starts)
        if self.blocks_per_zone is not None:
            require_int(self.blocks_per_zone, "blocks_per_zone")
            if self.blocks_per_zone < 0:
                raise InputContractError("blocks_per_zone must be >= 0")
            if self.blocks_per_zone > slots:
                raise InputContractError(
                    f"blocks_per_zone {self.blocks_per_zone} exceeds "
                    f"the {slots} candidate starts per zone")
            total = self.blocks_per_zone * n_zones
            if total > self.cap * slots:
                raise InputContractError(
                    f"infeasible equal-hours request: {total} blocks "
                    f"cannot fit cap {self.cap} x {slots} candidate "
                    "starts; the optimiser would silently return "
                    "unequal zone-hours, breaking the fairness floor")
        else:
            require_int(self.max_blocks_per_zone,
                        "max_blocks_per_zone")
            if self.max_blocks_per_zone < 0:
                raise InputContractError(
                    "max_blocks_per_zone must be >= 0")
            if self.total_blocks is not None:
                require_int(self.total_blocks, "total_blocks")
                if self.total_blocks < 0:
                    raise InputContractError("total_blocks must be >= 0")
            total = 4 * n_zones if self.total_blocks is None \
                else self.total_blocks
            ceiling = min(self.max_blocks_per_zone, slots) * n_zones
            if total > ceiling:
                raise InputContractError(
                    f"infeasible block budget: total_blocks {total} "
                    f"exceeds max_blocks_per_zone ceiling {ceiling}")
            if total > self.cap * slots:
                raise InputContractError(
                    f"infeasible block budget: {total} blocks cannot "
                    f"fit cap {self.cap} x {slots} candidate starts")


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
        if not isinstance(self.name, str) or not self.name:
            raise InputContractError("scenario name must be a string")
        validate_zone_j(self.zone_j)
        require_int(self.households_per_junction,
                    "households_per_junction")
        if self.households_per_junction < 1:
            raise InputContractError(
                "households_per_junction must be >= 1")
        persons = require_finite_number(self.persons_per_household,
                                        "persons_per_household")
        if persons <= 0:
            raise InputContractError(
                "persons_per_household must be positive")
        need = require_finite_number(
            self.need_litres_per_capita_day,
            "need_litres_per_capita_day")
        if need < 0:
            raise InputContractError(
                "need_litres_per_capita_day must be >= 0")
        for field_name in ("tank_cap", "pop", "hh"):
            if not isinstance(getattr(self, field_name),
                              (list, tuple)):
                raise InputContractError(
                    f"{field_name} must be a list of numbers")
        n = self.n_households
        if len(self.pop) != n or len(self.hh) != n:
            raise InputContractError("tank_cap/pop/hh length mismatch")
        if n != self.n_junctions * self.households_per_junction:
            raise InputContractError(
                "households must group evenly by junction "
                f"({n} != {self.n_junctions} x "
                f"{self.households_per_junction})")
        for c in self.tank_cap:
            if require_finite_number(c, "tank capacity") <= 0:
                raise InputContractError(
                    "tank capacities must be positive")
        for p in self.pop:
            if require_finite_number(p, "population") < 0:
                raise InputContractError(
                    "population must be non-negative")
        for h in self.hh:
            if require_finite_number(h, "households") < 0:
                raise InputContractError(
                    "households (hh) must be non-negative")
        if sum(self.pop) <= 0:
            raise InputContractError(
                "total population must be positive (per-capita "
                "metrics are undefined for an empty population)")
        if sum(self.hh) <= 0:
            raise InputContractError(
                "total households (hh) must be positive")
