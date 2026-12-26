"""Takt, bottleneck, line efficiency and a precedence-respecting rebalance.

The rebalance uses the Ranked Positional Weight heuristic (Helgeson and Birnie).
It is a heuristic, not an optimiser: it will not always find the minimum number
of stations, and the theoretical minimum it reports alongside is there so you
can see how far off it landed rather than being told a good answer is the best
answer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class StationLoad:
    station: str
    elements: tuple
    time_s: float
    idle_s: float


@dataclass(frozen=True)
class BalanceResult:
    takt_s: float
    station_loads: tuple
    bottleneck_station: str
    bottleneck_time_s: float
    total_work_s: float
    n_stations: int
    efficiency: float
    balance_loss: float
    theoretical_min_stations: int
    meets_takt: bool
    output_per_shift: float
    warnings: tuple = ()


def takt_time_s(available_time_s: float, demand_units: int) -> float:
    """Takt is the customer's drumbeat, not the line's speed.

    available_time_s is time the line is *scheduled* to run: shift length minus
    planned breaks and planned changeovers. Using gross shift length here is the
    commonest way a takt calculation comes out optimistic.
    """
    if available_time_s <= 0:
        raise ValueError("available time must be positive")
    if demand_units <= 0:
        raise ValueError("demand must be positive")
    return available_time_s / demand_units


def summarise(
    results: list,
    available_time_s: float,
    demand_units: int,
) -> BalanceResult:
    """Current state: how the work actually sits across stations today."""
    takt = takt_time_s(available_time_s, demand_units)

    by_station: dict = {}
    for r in results:
        by_station.setdefault(r.station, []).append(r)

    # Stations sort naturally when they are numbers, lexically otherwise.
    def key(name: str):
        try:
            return (0, float(name))
        except ValueError:
            return (1, name)

    loads: list = []
    for name in sorted(by_station, key=key):
        rows = by_station[name]
        t = sum(r.standard_time_s for r in rows)
        loads.append(
            StationLoad(
                station=name,
                elements=tuple(r.element_id for r in rows),
                time_s=t,
                idle_s=max(0.0, takt - t),
            )
        )

    total_work = sum(r.standard_time_s for r in results)
    bottleneck = max(loads, key=lambda s: s.time_s)
    n = len(loads)
    efficiency = total_work / (n * bottleneck.time_s) if bottleneck.time_s else 0.0

    warnings: list = []
    if bottleneck.time_s > takt:
        warnings.append(
            f"station {bottleneck.station} at {bottleneck.time_s:.1f}s exceeds "
            f"takt {takt:.1f}s — the line cannot meet demand as balanced, "
            "whatever the average says"
        )
    if any(not r.adequate for r in results):
        bad = [r.element_id for r in results if not r.adequate]
        warnings.append(
            "balance computed from elements with inadequate sample size: "
            + ", ".join(bad)
        )

    return BalanceResult(
        takt_s=takt,
        station_loads=tuple(loads),
        bottleneck_station=bottleneck.station,
        bottleneck_time_s=bottleneck.time_s,
        total_work_s=total_work,
        n_stations=n,
        efficiency=efficiency,
        balance_loss=1 - efficiency,
        theoretical_min_stations=math.ceil(total_work / takt),
        meets_takt=bottleneck.time_s <= takt,
        output_per_shift=available_time_s / bottleneck.time_s
        if bottleneck.time_s
        else 0.0,
        warnings=tuple(warnings),
    )


# ------------------------------------------------------------- rebalance


def _positional_weights(results: list) -> dict:
    """Each element's own time plus the time of everything that follows it."""
    by_id = {r.element_id: r for r in results}
    successors: dict = {r.element_id: set() for r in results}
    for r in results:
        for p in getattr(r, "predecessors", ()) or ():
            if p in successors:
                successors[p].add(r.element_id)

    memo: dict = {}

    def weight(eid: str, seen: frozenset = frozenset()) -> float:
        if eid in memo:
            return memo[eid]
        if eid in seen:
            raise ValueError(f"precedence cycle involving {eid}")
        own = by_id[eid].standard_time_s
        downstream = max(
            (weight(s, seen | {eid}) for s in successors[eid]), default=0.0
        )
        memo[eid] = own + downstream
        return memo[eid]

    return {r.element_id: weight(r.element_id) for r in results}


def rebalance(
    results: list,
    takt_s: float,
    predecessors: dict | None = None,
) -> list:
    """Ranked Positional Weight assignment into stations of at most takt_s.

    predecessors maps element_id -> iterable of element_ids that must be done
    first. Elements with no entry are treated as unconstrained, which is the
    right default for a manual line where most elements genuinely can move.

    An element longer than takt cannot be assigned anywhere and raises, because
    the real answer there is to split the element or change the method, not to
    shuffle stations.
    """
    preds = {r.element_id: tuple(predecessors.get(r.element_id, ()))
             for r in results} if predecessors else {
        r.element_id: tuple(getattr(r, "predecessors", ()) or ()) for r in results
    }

    too_long = [
        r.element_id for r in results if r.standard_time_s > takt_s + 1e-9
    ]
    if too_long:
        raise ValueError(
            "element(s) longer than takt, no assignment can fix this — split "
            "the element or change the method: " + ", ".join(too_long)
        )

    # attach predecessors for the weight walk
    class _Row:
        def __init__(self, r):
            self.element_id = r.element_id
            self.standard_time_s = r.standard_time_s
            self.predecessors = preds[r.element_id]

    rows = [_Row(r) for r in results]
    weights = _positional_weights(rows)

    unassigned = sorted(
        (r.element_id for r in results), key=lambda e: -weights[e]
    )
    times = {r.element_id: r.standard_time_s for r in results}
    assigned: set = set()
    stations: list = []

    while unassigned:
        bucket: list = []
        load = 0.0
        progressed = True
        while progressed:
            progressed = False
            for eid in list(unassigned):
                ready = all(p in assigned for p in preds[eid])
                if ready and load + times[eid] <= takt_s + 1e-9:
                    bucket.append(eid)
                    assigned.add(eid)
                    unassigned.remove(eid)
                    load += times[eid]
                    progressed = True
        if not bucket:
            raise ValueError(
                "precedence constraints make this unassignable; check for a "
                "cycle in the predecessor list"
            )
        stations.append(
            StationLoad(
                station=str(len(stations) + 1),
                elements=tuple(bucket),
                time_s=load,
                idle_s=max(0.0, takt_s - load),
            )
        )

    return stations


def efficiency_of(stations: list) -> float:
    if not stations:
        return 0.0
    total = sum(s.time_s for s in stations)
    peak = max(s.time_s for s in stations)
    return total / (len(stations) * peak) if peak else 0.0
