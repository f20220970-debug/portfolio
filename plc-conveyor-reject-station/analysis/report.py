"""Turn a downtime log into an OEE reading, a Pareto and two charts.

    python -m analysis.report --log out/downtime_log.csv \
        --summary out/shift_summary.json --out out
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .oee import (  # noqa: E402
    OEEInputs,
    Stoppage,
    codes_to_recover,
    compute_oee,
    pareto,
)

INK = "#1f2933"
GRID = "#d8dee4"
BAR = "#3d6b9c"
BAR_PICK = "#c2561f"
LINE = "#6b7a88"


def load(log: Path, summary: Path) -> tuple:
    with summary.open() as fh:
        s = json.load(fh)
    stoppages = []
    with log.open() as fh:
        for row in csv.DictReader(fh):
            stoppages.append(
                Stoppage(
                    code=int(row["code"]),
                    name=row["name"],
                    duration_s=float(row["duration_s"]),
                )
            )
    return s, stoppages


def chart_pareto(rows: list, picked: set, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.6))
    names = [r.name for r in rows]
    mins = [r.downtime_s / 60 for r in rows]
    colours = [BAR_PICK if r.code in picked else BAR for r in rows]

    ax.bar(names, mins, color=colours, width=0.62)
    ax.set_ylabel("downtime, minutes", color=INK)
    ax.tick_params(axis="x", rotation=20, colors=INK)
    ax.tick_params(axis="y", colors=INK)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(GRID)

    ax2 = ax.twinx()
    cum = [r.cumulative_share * 100 for r in rows]
    ax2.plot(names, cum, marker="o", color=LINE, linewidth=1.6, markersize=4)
    ax2.axhline(80, color=LINE, linestyle=":", linewidth=1)
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("cumulative share, %", color=INK)
    ax2.tick_params(axis="y", colors=INK)
    for sp in ("top", "left", "bottom"):
        ax2.spines[sp].set_visible(False)
    ax2.spines["right"].set_color(GRID)

    ax.set_title(
        "Downtime by reason code — simulated run, not plant data",
        color=INK,
        loc="left",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def chart_oee_waterfall(res, planned_s: float, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    labels = ["Planned", "- Downtime", "- Speed loss", "- Quality loss", "Effective"]

    planned_min = planned_s / 60
    after_a = planned_min * res.availability
    after_p = after_a * res.performance
    after_q = after_p * res.quality

    values = [planned_min, after_a, after_p, after_q, after_q]
    colours = [BAR, BAR, BAR, BAR, BAR_PICK]
    ax.bar(labels, values, color=colours, width=0.6)
    for x, v in enumerate(values):
        ax.text(x, v + planned_min * 0.015, f"{v:,.0f}", ha="center",
                color=INK, fontsize=9)

    ax.set_ylabel("equivalent minutes of good output", color=INK)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(GRID)
    ax.tick_params(colors=INK)
    ax.set_title(
        f"Where the shift went — OEE {res.oee * 100:.1f}%",
        color=INK, loc="left", fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--log", type=Path, default=Path("out/downtime_log.csv"))
    ap.add_argument("--summary", type=Path, default=Path("out/shift_summary.json"))
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--ideal-cycle-s", type=float, default=1.0)
    ap.add_argument("--target", type=float, default=0.8)
    args = ap.parse_args()

    summary, stoppages = load(args.log, args.summary)
    planned_s = summary["elapsed_ms"] / 1000

    res = compute_oee(
        OEEInputs(
            planned_production_time_s=planned_s,
            ideal_cycle_time_s=args.ideal_cycle_s,
            total_count=summary["cnt_total"],
            reject_count=summary["cnt_reject"],
            stoppages=stoppages,
        )
    )
    rows = pareto(stoppages)
    picked = codes_to_recover(rows, args.target)
    picked_codes = {r.code for r in picked}

    args.out.mkdir(parents=True, exist_ok=True)
    chart_pareto(rows, picked_codes, args.out / "downtime_pareto.png")
    chart_oee_waterfall(res, planned_s, args.out / "oee_waterfall.png")

    print(f"\nSimulated run of {planned_s / 60:.0f} min — NOT plant data\n")
    print(f"  Availability   {res.availability * 100:6.1f}%")
    print(f"  Performance    {res.performance * 100:6.1f}%")
    print(f"  Quality        {res.quality * 100:6.1f}%")
    print(f"  OEE            {res.oee * 100:6.1f}%")
    print(f"  Run time       {res.run_time_s / 60:6.1f} min")
    print(f"  Downtime       {res.downtime_s / 60:6.1f} min "
          f"over {len(stoppages)} stoppages")
    if res.mtbf_s:
        print(f"  MTBF           {res.mtbf_s / 60:6.1f} min")
        print(f"  MTTR           {res.mttr_s / 60:6.1f} min")
    for note in res.notes:
        print(f"  note: {note}")

    print("\n  Pareto by minutes lost")
    print(f"  {'code':<16}{'n':>4}{'min':>9}{'share':>9}{'cum':>8}")
    for r in rows:
        print(
            f"  {r.name:<16}{r.occurrences:>4}{r.downtime_s / 60:>9.1f}"
            f"{r.share * 100:>8.1f}%{r.cumulative_share * 100:>7.1f}%"
        )

    names = ", ".join(r.name for r in picked)
    recovered = picked[-1].cumulative_share if picked else 0.0
    mins = sum(r.downtime_s for r in picked) / 60
    print(
        f"\n  Fixing {len(picked)} of {len(rows)} reason codes ({names}) "
        f"recovers {recovered * 100:.0f}% of downtime, {mins:.0f} min.\n"
    )


if __name__ == "__main__":
    main()
