"""Command line: read a sheet, print the study, draw the charts.

    python -m tms.cli study   --obs data/observations.csv --demand 420 --minutes 450
    python -m tms.cli balance --obs data/observations.csv --demand 420 --minutes 450
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .balance import efficiency_of, rebalance, summarise
from .charts import before_after, yamazumi
from .core import ALLOWANCE_ON_NORMAL, ALLOWANCE_ON_TOTAL, analyse
from .io import load_observations, predecessor_map


def _load(args):
    els = load_observations(args.obs)
    results = analyse(
        els,
        basis=args.basis,
        precision=args.precision,
        confidence=args.confidence,
    )
    return els, results


def _print_study(results) -> None:
    print(f"\n{'id':<6}{'element':<26}{'st':>4}{'n':>4}{'OT':>8}{'CV':>7}"
          f"{'rate':>7}{'NT':>8}{'ST':>8}{'need':>6}")
    print("-" * 84)
    for r in results:
        flag = " " if r.adequate else "*"
        print(
            f"{r.element_id:<6}{r.name[:25]:<26}{r.station:>4}{r.n:>4}"
            f"{r.observed_time_s:>8.2f}{r.cv:>7.2f}{r.rating:>7.2f}"
            f"{r.normal_time_s:>8.2f}{r.standard_time_s:>8.2f}"
            f"{r.required_n:>5}{flag}"
        )
    total = sum(r.standard_time_s for r in results)
    print("-" * 84)
    print(f"{'':<36}{'total standard time':>24}{total:>10.2f}s")
    print(f"  allowance basis: {results[0].allowance_basis}")

    warned = [(r.element_id, w) for r in results for w in r.warnings]
    if warned:
        print("\n  Warnings")
        for eid, w in warned:
            print(f"    {eid}: {w}")


def _print_balance(bal) -> None:
    print(f"\n  Takt                 {bal.takt_s:7.2f} s")
    print(f"  Total work content   {bal.total_work_s:7.2f} s")
    print(f"  Stations             {bal.n_stations:7d}  "
          f"(theoretical minimum {bal.theoretical_min_stations})")
    print(f"  Bottleneck           station {bal.bottleneck_station} at "
          f"{bal.bottleneck_time_s:.2f} s")
    print(f"  Line efficiency      {bal.efficiency * 100:7.1f}%")
    print(f"  Balance loss         {bal.balance_loss * 100:7.1f}%")
    print(f"  Meets takt           {'yes' if bal.meets_takt else 'NO'}")
    print(f"  Output per shift     {bal.output_per_shift:7.0f} units")
    print("\n  Station loading")
    for s in bal.station_loads:
        bar = "#" * int(round(s.time_s / bal.takt_s * 30))
        print(f"    {s.station:>3}  {s.time_s:6.2f}s  idle {s.idle_s:5.2f}s  {bar}")
    for w in bal.warnings:
        print(f"\n  ! {w}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["study", "balance"])
    ap.add_argument("--obs", type=Path, required=True)
    ap.add_argument("--demand", type=int, default=0,
                    help="units required in the period")
    ap.add_argument("--minutes", type=float, default=0,
                    help="scheduled run time in the period, breaks removed")
    ap.add_argument("--basis", default=ALLOWANCE_ON_NORMAL,
                    choices=[ALLOWANCE_ON_NORMAL, ALLOWANCE_ON_TOTAL])
    ap.add_argument("--precision", type=float, default=0.05)
    ap.add_argument("--confidence", type=float, default=0.95)
    ap.add_argument("--out", type=Path, default=Path("out"))
    args = ap.parse_args(argv)

    els, results = _load(args)
    _print_study(results)

    if args.command == "study":
        return

    if not (args.demand and args.minutes):
        ap.error("balance needs --demand and --minutes")

    bal = summarise(results, args.minutes * 60, args.demand)
    _print_balance(bal)

    args.out.mkdir(parents=True, exist_ok=True)
    times = {r.element_id: r.standard_time_s for r in results}
    yamazumi(
        list(bal.station_loads), times, bal.takt_s,
        args.out / "yamazumi_before.png",
        subtitle=f"as observed — efficiency {bal.efficiency * 100:.1f}%",
    )

    try:
        after = rebalance(results, bal.takt_s, predecessor_map(els))
    except ValueError as exc:
        print(f"\n  Cannot rebalance: {exc}")
        return

    eff = efficiency_of(after)
    print(f"\n  Proposed rebalance (ranked positional weight)")
    for s in after:
        bar = "#" * int(round(s.time_s / bal.takt_s * 30))
        print(f"    {s.station:>3}  {s.time_s:6.2f}s  idle {s.idle_s:5.2f}s  {bar}"
              f"   {', '.join(s.elements)}")
    print(f"\n  Stations {bal.n_stations} -> {len(after)}, "
          f"efficiency {bal.efficiency * 100:.1f}% -> {eff * 100:.1f}%")
    if len(after) >= bal.n_stations and eff <= bal.efficiency:
        print("  The heuristic found nothing better. That is an answer too.")

    yamazumi(
        after, times, bal.takt_s, args.out / "yamazumi_after.png",
        title="Yamazumi — proposed rebalance",
        subtitle=f"ranked positional weight — efficiency {eff * 100:.1f}%",
    )
    before_after(
        list(bal.station_loads), after, bal.takt_s,
        args.out / "yamazumi_before_after.png",
    )
    print(f"\n  Charts written to {args.out}/\n")


if __name__ == "__main__":
    main()
