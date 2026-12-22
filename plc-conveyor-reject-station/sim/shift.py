"""Simulate a production run against the real PLC logic and emit a shift log.

IMPORTANT: this is a simulated run, not plant data. Every number it produces
comes from the models in scenarios.py driving the program in softplc.py. It is
here so the OEE and Pareto code has something to chew on and so the fault paths
can be exercised end to end. Do not present its output as measured plant
performance.

What is real about it: the stoppages come from the program's own fault logic
reacting to field conditions, not from a table of made-up downtime. If the
interlocks were wrong, this log would be wrong in the same way the machine
would be.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import asdict
from pathlib import Path

from scenarios import Cylinder, Station
from softplc import F_NONE, ST_RUNNING

# Fault injection rates, expressed as expected occurrences per hour of run time.
# Loosely shaped after a light-duty reject station: jams are common and quick,
# pneumatic faults are rare and slow because someone has to find the leak.
DEFAULT_RATES = {
    "jam": 9.0,
    "air_loss": 0.8,
    "motor_fault": 0.4,
    "cyl_stick": 1.2,
}

# How long the operator or technician takes to clear each, in seconds.
DEFAULT_REPAIR_S = {
    "jam": (25, 70),
    "air_loss": (180, 420),
    "motor_fault": (240, 600),
    "cyl_stick": (90, 240),
}

IDEAL_CYCLE_S = 1.0  # one part per second at design rate
TAKT_MS = 1000


def simulate(
    minutes: float = 60.0,
    seed: int = 11,
    reject_rate: float = 0.04,
    rates: dict | None = None,
    repair_s: dict | None = None,
) -> dict:
    rng = random.Random(seed)
    rates = rates or DEFAULT_RATES
    repair_s = repair_s or DEFAULT_REPAIR_S

    st = Station().online()
    horizon_ms = int(minutes * 60_000)

    # Pre-roll the fault schedule so a run is reproducible from the seed alone.
    schedule: list = []
    for kind, per_hour in rates.items():
        n = rng.poisson(per_hour * minutes / 60) if hasattr(rng, "poisson") else _pois(
            rng, per_hour * minutes / 60
        )
        for _ in range(n):
            schedule.append((rng.uniform(0, horizon_ms), kind))
    schedule.sort()

    events: list = []
    next_event = 0
    parts_fed = 0

    while st.plc.t_ms < horizon_ms:
        # Fire any scheduled fault whose time has come.
        if next_event < len(schedule) and st.plc.t_ms >= schedule[next_event][0]:
            _, kind = schedule[next_event]
            next_event += 1
            lo, hi = repair_s[kind]
            repair_ms = int(rng.uniform(lo, hi) * 1000)
            t_start = st.plc.t_ms
            _inject(st, kind, repair_ms)
            events.append(
                {
                    "kind": kind,
                    "code": st.run.snapshots[-1].fault_code,
                    "start_ms": t_start,
                }
            )
            _recover(st)
            continue

        st.feed_part(reject=rng.random() < reject_rate, gap_ms=TAKT_MS)
        parts_fed += 1

    stoppages = st.downtime
    return {
        "minutes": minutes,
        "seed": seed,
        "parts_fed": parts_fed,
        "cnt_total": st.last.cnt_total,
        "cnt_reject": st.last.cnt_reject,
        "running_ms": st.running_ms,
        "elapsed_ms": st.plc.t_ms,
        "stoppages": [
            {
                "code": e.code,
                "name": e.name,
                "start_ms": e.start_ms,
                "end_ms": e.end_ms,
                "duration_s": (e.duration_ms or 0) / 1000,
            }
            for e in stoppages
            if e.duration_ms
        ],
    }


def _pois(rng: random.Random, lam: float) -> int:
    """Knuth's Poisson sampler. random.Random has no poisson of its own."""
    import math

    limit = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _inject(st: Station, kind: str, repair_ms: int) -> None:
    """Hold the field condition for the repair time, then release it."""
    if kind == "jam":
        st.hold(st.base.with_(pe_inspect=True), 3200)
        st.hold(st.base.with_(pe_inspect=True), repair_ms)
        st.hold(st.base, 200)
    elif kind == "air_loss":
        st.hold(st.base.with_(air_ok=False), repair_ms)
        st.hold(st.base, 200)
    elif kind == "motor_fault":
        st.hold(st.base.with_(motor_ok=False), repair_ms)
        st.hold(st.base, 200)
    elif kind == "cyl_stick":
        st.cyl.stick_extending = True
        st.pulse(st.base, ms=80, pe_reject=True, reject_flag=True)
        st.hold(st.base, 800)
        st.hold(st.base, repair_ms)
        st.cyl.stick_extending = False
        st.hold(st.base, 400)
    else:  # pragma: no cover - guarded by the rates table
        raise ValueError(f"unknown fault kind {kind!r}")


def _recover(st: Station) -> None:
    st.pulse(st.base, ms=100, reset_pb=True)
    st.pulse(st.base, ms=100, start_pb=True)


def write_outputs(result: dict, outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)

    with (outdir / "downtime_log.csv").open("w", newline="") as fh:
        w = csv.DictWriter(
            fh, fieldnames=["code", "name", "start_ms", "end_ms", "duration_s"]
        )
        w.writeheader()
        for s in result["stoppages"]:
            w.writerow(s)

    with (outdir / "shift_summary.json").open("w") as fh:
        json.dump(
            {k: v for k, v in result.items() if k != "stoppages"}, fh, indent=2
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--minutes", type=float, default=60.0)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", type=Path, default=Path("out"))
    args = ap.parse_args()

    result = simulate(minutes=args.minutes, seed=args.seed)
    write_outputs(result, args.out)
    print(
        f"simulated {result['minutes']:.0f} min, "
        f"{result['cnt_total']} parts, "
        f"{len(result['stoppages'])} stoppages -> {args.out}"
    )


if __name__ == "__main__":
    main()
