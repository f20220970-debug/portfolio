"""Yamazumi chart: stacked element times per station against takt."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

INK = "#1f2933"
GRID = "#d8dee4"
TAKT = "#c2561f"
PALETTE = [
    "#3d6b9c", "#5d8aa8", "#7fa6c4", "#a2c0d8",
    "#4e7a5e", "#6f9a7c", "#93b89e", "#b7d2bd",
]


def yamazumi(
    station_loads: list,
    element_times: dict,
    takt_s: float,
    out: Path | str,
    title: str = "Yamazumi — standard time by station",
    subtitle: str | None = None,
) -> Path:
    """station_loads: StationLoad objects. element_times: element_id -> seconds."""
    out = Path(out)
    fig, ax = plt.subplots(figsize=(max(6.5, 1.5 * len(station_loads) + 3), 4.8))

    names = [s.station for s in station_loads]
    for idx, s in enumerate(station_loads):
        bottom = 0.0
        for j, eid in enumerate(s.elements):
            t = element_times[eid]
            ax.bar(
                idx, t, bottom=bottom, width=0.58,
                color=PALETTE[j % len(PALETTE)],
                edgecolor="white", linewidth=0.8,
            )
            if t > takt_s * 0.06:
                ax.text(
                    idx, bottom + t / 2, eid,
                    ha="center", va="center", fontsize=8, color="white",
                )
            bottom += t
        ax.text(
            idx, bottom + takt_s * 0.02, f"{bottom:.1f}s",
            ha="center", fontsize=9, color=INK,
        )

    ax.axhline(takt_s, color=TAKT, linewidth=1.6, linestyle="--")
    ax.text(
        len(station_loads) - 0.4, takt_s, f"  takt {takt_s:.1f}s",
        color=TAKT, va="bottom", fontsize=9,
    )

    ax.set_xticks(range(len(names)))
    ax.set_xticklabels([f"Station {n}" for n in names], color=INK)
    ax.set_ylabel("standard time, seconds", color=INK)
    ax.set_axisbelow(True)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    for sp in ("left", "bottom"):
        ax.spines[sp].set_color(GRID)
    ax.tick_params(colors=INK)
    ax.set_title(
        title, color=INK, loc="left", fontsize=11,
        pad=24 if subtitle else 10,
    )
    if subtitle:
        ax.text(
            0, 1.012, subtitle, transform=ax.transAxes,
            color="#5b6670", fontsize=9, va="bottom",
        )

    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def before_after(
    before: list, after: list, takt_s: float, out: Path | str
) -> Path:
    """Two Yamazumis side by side. The only chart that settles the argument."""
    out = Path(out)
    fig, axes = plt.subplots(
        1, 2, figsize=(max(10, 1.3 * (len(before) + len(after)) + 4), 4.8),
        sharey=True,
    )
    for ax, loads, label in zip(axes, (before, after), ("Before", "After")):
        for idx, s in enumerate(loads):
            bottom = 0.0
            for j, _eid in enumerate(s.elements):
                pass
            ax.bar(
                idx, s.time_s, width=0.58,
                color=PALETTE[0] if label == "Before" else PALETTE[4],
            )
            ax.text(
                idx, s.time_s + takt_s * 0.02, f"{s.time_s:.1f}s",
                ha="center", fontsize=9, color=INK,
            )
        ax.axhline(takt_s, color=TAKT, linewidth=1.5, linestyle="--")
        ax.set_xticks(range(len(loads)))
        ax.set_xticklabels([f"S{s.station}" for s in loads], color=INK)
        ax.set_title(label, color=INK, loc="left", fontsize=11)
        ax.set_axisbelow(True)
        ax.yaxis.grid(True, color=GRID, linewidth=0.8)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(GRID)
        ax.tick_params(colors=INK)
    axes[0].set_ylabel("standard time, seconds", color=INK)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out
