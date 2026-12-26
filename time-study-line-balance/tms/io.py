"""Read an observation sheet into Elements.

One row per timed cycle. Element metadata repeats on every row because that is
what a sheet filled in at the line actually looks like, and because repeating it
lets the loader catch the case where the same element was given two different
ratings halfway through — which happens, and which silently changes the answer.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .core import Element

REQUIRED = {"element_id", "element", "station", "cycle", "observed_time_s"}


def load_observations(path: Path | str) -> list:
    path = Path(path)
    with path.open(newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if any(v.strip() for v in r.values())]

    if not rows:
        raise ValueError(f"{path} has no data rows")

    missing = REQUIRED - set(rows[0])
    if missing:
        raise ValueError(f"{path} is missing column(s): {', '.join(sorted(missing))}")

    elements: dict = {}
    for i, row in enumerate(rows, start=2):
        eid = row["element_id"].strip()
        if not eid:
            raise ValueError(f"{path} line {i}: blank element_id")

        try:
            t = float(row["observed_time_s"])
        except ValueError:
            raise ValueError(
                f"{path} line {i}: observed_time_s {row['observed_time_s']!r} "
                "is not a number"
            ) from None
        if t <= 0:
            raise ValueError(f"{path} line {i}: observed_time_s must be positive")

        rating = float(row.get("rating") or 1.0)
        allowance = float(row.get("allowance_pct") or 0.15)
        if allowance > 1:  # someone typed 15 meaning 15%
            allowance = allowance / 100
        preds = tuple(
            p.strip()
            for p in (row.get("predecessors") or "").split(";")
            if p.strip()
        )

        if eid not in elements:
            elements[eid] = Element(
                element_id=eid,
                name=row["element"].strip(),
                station=row["station"].strip(),
                rating=rating,
                allowance_pct=allowance,
                predecessors=preds,
            )
        else:
            el = elements[eid]
            if abs(el.rating - rating) > 1e-9:
                raise ValueError(
                    f"{path} line {i}: element {eid} has rating {rating} here "
                    f"but {el.rating} earlier. Pick one and say why in notes"
                )
            if el.station != row["station"].strip():
                raise ValueError(
                    f"{path} line {i}: element {eid} is on station "
                    f"{row['station'].strip()} here but {el.station} earlier"
                )

        elements[eid].times_s.append(t)

    return list(elements.values())


def predecessor_map(elements: list) -> dict:
    return {e.element_id: e.predecessors for e in elements}
