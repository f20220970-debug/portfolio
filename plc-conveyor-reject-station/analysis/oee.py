"""OEE, MTBF/MTTR and a downtime Pareto over reason-coded stoppages.

The reason codes here are the same integers the PLC writes to FAULT_CODE, so a
stoppage on the machine and a bar on the Pareto are the same object. That is the
whole point of coding faults in the program rather than writing them on a
clipboard afterwards.

Definitions follow the standard six-big-losses formulation:

    Availability = Run Time / Planned Production Time
    Performance  = (Ideal Cycle Time x Total Count) / Run Time
    Quality      = Good Count / Total Count
    OEE          = Availability x Performance x Quality

Performance is capped at 1.0 and the reason is recorded rather than hidden: a
value above 1.0 means the ideal cycle time is wrong, not that the line beat
physics, and silently clamping it without saying so is how a bad standard
survives for years.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Stoppage:
    code: int
    name: str
    duration_s: float


@dataclass
class OEEInputs:
    planned_production_time_s: float
    ideal_cycle_time_s: float
    total_count: int
    reject_count: int
    stoppages: list = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.planned_production_time_s <= 0:
            raise ValueError("planned production time must be positive")
        if self.ideal_cycle_time_s <= 0:
            raise ValueError("ideal cycle time must be positive")
        if self.total_count < 0 or self.reject_count < 0:
            raise ValueError("counts cannot be negative")
        if self.reject_count > self.total_count:
            raise ValueError("reject count cannot exceed total count")


@dataclass(frozen=True)
class OEEResult:
    availability: float
    performance: float
    quality: float
    oee: float
    run_time_s: float
    downtime_s: float
    good_count: int
    mtbf_s: float | None
    mttr_s: float | None
    performance_uncapped: float
    notes: tuple = ()

    @property
    def performance_was_capped(self) -> bool:
        return self.performance_uncapped > 1.0


def compute_oee(inp: OEEInputs) -> OEEResult:
    downtime_s = sum(s.duration_s for s in inp.stoppages)
    run_time_s = inp.planned_production_time_s - downtime_s
    notes: list[str] = []

    if run_time_s <= 0:
        raise ValueError(
            "downtime meets or exceeds planned production time; "
            "check the shift boundaries before reading anything into this"
        )

    availability = run_time_s / inp.planned_production_time_s

    if inp.total_count == 0:
        return OEEResult(
            availability=availability,
            performance=0.0,
            quality=0.0,
            oee=0.0,
            run_time_s=run_time_s,
            downtime_s=downtime_s,
            good_count=0,
            mtbf_s=_mtbf(run_time_s, len(inp.stoppages)),
            mttr_s=_mttr(downtime_s, len(inp.stoppages)),
            performance_uncapped=0.0,
            notes=("no parts produced; performance and quality are undefined",),
        )

    performance_uncapped = (inp.ideal_cycle_time_s * inp.total_count) / run_time_s
    performance = min(1.0, performance_uncapped)
    if performance_uncapped > 1.0:
        notes.append(
            f"performance computed at {performance_uncapped:.3f} and was capped "
            "at 1.0; the ideal cycle time is understated, not beaten"
        )

    good_count = inp.total_count - inp.reject_count
    quality = good_count / inp.total_count

    return OEEResult(
        availability=availability,
        performance=performance,
        quality=quality,
        oee=availability * performance * quality,
        run_time_s=run_time_s,
        downtime_s=downtime_s,
        good_count=good_count,
        mtbf_s=_mtbf(run_time_s, len(inp.stoppages)),
        mttr_s=_mttr(downtime_s, len(inp.stoppages)),
        performance_uncapped=performance_uncapped,
        notes=tuple(notes),
    )


def _mtbf(run_time_s: float, failures: int) -> float | None:
    """Mean time between failures, measured over run time rather than wall time.

    Returns None with no failures: an infinite MTBF is not a number anyone
    should be putting in a report off one shift.
    """
    return None if failures == 0 else run_time_s / failures


def _mttr(downtime_s: float, failures: int) -> float | None:
    return None if failures == 0 else downtime_s / failures


# ------------------------------------------------------------------ Pareto


@dataclass(frozen=True)
class ParetoRow:
    code: int
    name: str
    occurrences: int
    downtime_s: float
    share: float
    cumulative_share: float


def pareto(stoppages: list) -> list:
    """Reason codes ordered by minutes lost, with a cumulative share.

    Ordered by total downtime, not by count. The code that trips twenty times a
    shift and clears in four seconds is a nuisance; the one that trips twice and
    takes twenty minutes is the shift. Counting occurrences puts them the wrong
    way round, which is the commonest way a Pareto sends a team after the wrong
    problem.
    """
    if not stoppages:
        return []

    by_code: dict = {}
    for s in stoppages:
        hit = by_code.setdefault(s.code, {"name": s.name, "n": 0, "secs": 0.0})
        hit["n"] += 1
        hit["secs"] += s.duration_s

    total = sum(v["secs"] for v in by_code.values())
    rows = sorted(by_code.items(), key=lambda kv: -kv[1]["secs"])

    out: list = []
    running = 0.0
    for code, v in rows:
        share = v["secs"] / total if total else 0.0
        running += share
        out.append(
            ParetoRow(
                code=code,
                name=v["name"],
                occurrences=v["n"],
                downtime_s=v["secs"],
                share=share,
                cumulative_share=running,
            )
        )
    return out


def codes_to_recover(rows: list, target_share: float = 0.8) -> list:
    """The shortest prefix of the Pareto that recovers target_share of downtime.

    This is the answer the question is actually asking: not 'what broke most'
    but 'what is the smallest set of things I have to fix to get most of the
    time back'.
    """
    if not 0 < target_share <= 1:
        raise ValueError("target_share must be in (0, 1]")
    picked: list = []
    for row in rows:
        picked.append(row)
        if row.cumulative_share >= target_share:
            break
    return picked
