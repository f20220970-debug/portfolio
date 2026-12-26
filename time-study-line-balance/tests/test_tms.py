"""Tests for the time study and line balance.

Hand-worked numbers first, then encoded.
"""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tms.balance import (  # noqa: E402
    efficiency_of,
    rebalance,
    summarise,
    takt_time_s,
)
from tms.core import (  # noqa: E402
    ALLOWANCE_ON_NORMAL,
    ALLOWANCE_ON_TOTAL,
    Element,
    analyse,
    analyse_element,
)
from tms.io import load_observations  # noqa: E402


def el(**kw) -> Element:
    base = dict(
        element_id="E1", name="test", station="1", rating=1.0,
        allowance_pct=0.15, times_s=[10.0] * 10,
    )
    base.update(kw)
    return Element(**base)


# ------------------------------------------------------------- timing


def test_observed_normal_and_standard_time_by_hand():
    """OT 10 s, rating 1.10, allowance 15% on normal time.

    NT = 10 x 1.10          = 11.0
    ST = 11.0 x 1.15        = 12.65
    """
    e = el(rating=1.10, allowance_pct=0.15)
    assert e.observed_time_s == pytest.approx(10.0)
    assert e.normal_time_s == pytest.approx(11.0)
    assert e.standard_time_s(ALLOWANCE_ON_NORMAL) == pytest.approx(12.65)


def test_the_two_allowance_bases_do_not_agree_and_both_are_available():
    """15% on normal gives 11.50; 15% on total gives 11.7647. At 30% the gap is
    about 10%. Picking one silently is how two departments end up with two
    different standards for the same job."""
    e = el(rating=1.0, allowance_pct=0.15)
    on_normal = e.standard_time_s(ALLOWANCE_ON_NORMAL)
    on_total = e.standard_time_s(ALLOWANCE_ON_TOTAL)
    assert on_normal == pytest.approx(11.5)
    assert on_total == pytest.approx(10.0 / 0.85)
    assert on_total > on_normal


def test_unknown_allowance_basis_raises():
    with pytest.raises(ValueError):
        el().standard_time_s("something else")


def test_rating_and_allowance_are_validated():
    with pytest.raises(ValueError):
        el(rating=0)
    with pytest.raises(ValueError):
        el(allowance_pct=1.0)
    with pytest.raises(ValueError):
        el(allowance_pct=-0.1)


def test_no_observations_is_an_error_not_a_zero():
    with pytest.raises(ValueError, match="no observations"):
        el(times_s=[]).observed_time_s


# ------------------------------------------------- sample size adequacy


def test_required_observations_matches_the_formula():
    """n = (z s / (k xbar))^2, z = 1.96 at 95%, k = 0.05.

    times chosen so xbar = 10.0 and s = 1.0 exactly:
    n = (1.96 x 1 / (0.05 x 10))^2 = 3.92^2 = 15.3664 -> 16
    """
    e = el(times_s=[9.0, 11.0, 9.0, 11.0, 9.0, 11.0, 9.0, 11.0, 9.0, 11.0])
    assert e.observed_time_s == pytest.approx(10.0)
    assert e.std_s == pytest.approx(1.0540925, rel=1e-4)
    expected = (1.96 * e.std_s / (0.05 * 10.0)) ** 2
    import math

    assert e.required_observations(0.05, 0.95) == math.ceil(expected)


def test_zero_spread_needs_no_more_observations():
    assert el(times_s=[7.0] * 6).required_observations() == 0
    assert el(times_s=[7.0] * 6).sample_is_adequate()


def test_tighter_precision_demands_more_cycles():
    e = el(times_s=[9.0, 10.0, 11.0, 10.5, 9.5, 10.2])
    assert e.required_observations(0.02) > e.required_observations(0.10)


def test_unknown_confidence_level_raises_rather_than_guessing_a_z():
    with pytest.raises(ValueError, match="no z value"):
        el().required_observations(confidence=0.975)


# ----------------------------------------------------------- warnings


def test_few_cycles_is_warned_about():
    r = analyse_element(el(times_s=[10.0, 10.5, 9.5]))
    assert any("cycles timed" in w for w in r.warnings)


def test_high_variation_is_called_out_as_probably_two_elements():
    r = analyse_element(el(times_s=[2.0, 18.0, 3.0, 17.0, 2.5, 16.0]))
    assert r.cv > 0.25
    assert any("not one element" in w for w in r.warnings)


def test_implausible_rating_is_flagged():
    r = analyse_element(el(rating=1.6))
    assert any("outside the range" in w for w in r.warnings)


def test_inadequate_sample_sets_the_flag_not_just_a_message():
    r = analyse_element(el(times_s=[8.0, 12.0, 9.0, 11.0]), precision=0.01)
    assert r.adequate is False
    assert r.required_n > r.n


# --------------------------------------------------------------- takt


def test_takt_is_available_time_over_demand():
    assert takt_time_s(450 * 60, 1200) == pytest.approx(22.5)


@pytest.mark.parametrize("avail,demand", [(0, 10), (-1, 10), (600, 0), (600, -5)])
def test_takt_rejects_nonsense(avail, demand):
    with pytest.raises(ValueError):
        takt_time_s(avail, demand)


# ------------------------------------------------------------ balance


def _three_station_line():
    return [
        el(element_id="A", station="1", times_s=[10.0] * 8, allowance_pct=0.0),
        el(element_id="B", station="2", times_s=[20.0] * 8, allowance_pct=0.0),
        el(element_id="C", station="3", times_s=[12.0] * 8, allowance_pct=0.0),
    ]


def test_summarise_finds_the_bottleneck_and_efficiency_by_hand():
    """Work 10 + 20 + 12 = 42 s over 3 stations, peak 20 s.
    efficiency = 42 / (3 x 20) = 0.70, balance loss 0.30
    """
    res = analyse(_three_station_line())
    bal = summarise(res, available_time_s=600, demand_units=20)  # takt 30 s
    assert bal.bottleneck_station == "2"
    assert bal.bottleneck_time_s == pytest.approx(20.0)
    assert bal.total_work_s == pytest.approx(42.0)
    assert bal.efficiency == pytest.approx(42 / 60)
    assert bal.balance_loss == pytest.approx(1 - 42 / 60)
    assert bal.meets_takt is True
    assert bal.theoretical_min_stations == 2  # ceil(42 / 30)


def test_output_per_shift_is_set_by_the_bottleneck_not_the_average():
    res = analyse(_three_station_line())
    bal = summarise(res, available_time_s=600, demand_units=20)
    assert bal.output_per_shift == pytest.approx(600 / 20.0)


def test_bottleneck_over_takt_is_flagged_loudly():
    res = analyse(_three_station_line())
    bal = summarise(res, available_time_s=600, demand_units=40)  # takt 15 s
    assert bal.meets_takt is False
    assert any("exceeds takt" in w for w in bal.warnings)


def test_inadequate_samples_propagate_into_the_balance_warnings():
    els = _three_station_line()
    els[0].times_s = [5.0, 15.0]
    res = analyse(els)
    bal = summarise(res, available_time_s=600, demand_units=20)
    assert any("inadequate sample size" in w for w in bal.warnings)


# ---------------------------------------------------------- rebalance


def test_rebalance_respects_precedence():
    els = [
        el(element_id="A", station="1", times_s=[6.0] * 6, allowance_pct=0.0),
        el(element_id="B", station="1", times_s=[6.0] * 6, allowance_pct=0.0,
           predecessors=("A",)),
        el(element_id="C", station="2", times_s=[6.0] * 6, allowance_pct=0.0,
           predecessors=("B",)),
    ]
    res = analyse(els)
    stations = rebalance(res, takt_s=12.0, predecessors={
        "A": (), "B": ("A",), "C": ("B",)})
    order = [e for s in stations for e in s.elements]
    assert order.index("A") < order.index("B") < order.index("C")
    for s in stations:
        assert s.time_s <= 12.0 + 1e-9


def test_rebalance_refuses_an_element_longer_than_takt():
    """Shuffling stations cannot fix a 40 s element on a 30 s takt. The real
    answer is to split the element or change the method, and the tool should
    say so instead of returning something plausible."""
    els = [el(element_id="A", times_s=[40.0] * 6, allowance_pct=0.0)]
    with pytest.raises(ValueError, match="longer than takt"):
        rebalance(analyse(els), takt_s=30.0, predecessors={"A": ()})


def test_rebalance_detects_a_precedence_cycle():
    els = [
        el(element_id="A", times_s=[5.0] * 6, allowance_pct=0.0),
        el(element_id="B", times_s=[5.0] * 6, allowance_pct=0.0),
    ]
    with pytest.raises(ValueError):
        rebalance(analyse(els), takt_s=20.0,
                  predecessors={"A": ("B",), "B": ("A",)})


def test_rebalance_packs_independent_elements_tightly():
    els = [
        el(element_id=f"E{i}", station=str(i), times_s=[5.0] * 6,
           allowance_pct=0.0)
        for i in range(1, 7)
    ]
    res = analyse(els)
    stations = rebalance(res, takt_s=15.0, predecessors={e.element_id: () for e in els})
    assert len(stations) == 2
    assert efficiency_of(stations) == pytest.approx(1.0)


# ----------------------------------------------------------------- io


def _write(tmp_path, rows, name="obs.csv"):
    p = tmp_path / name
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return p


def test_loads_repeated_metadata_into_one_element(tmp_path):
    rows = [
        dict(element_id="E1", element="pick", station="1", cycle=c,
             observed_time_s=f"{4 + c * 0.1:.1f}", rating="1.00",
             allowance_pct="0.15", predecessors="")
        for c in range(1, 6)
    ]
    els = load_observations(_write(tmp_path, rows))
    assert len(els) == 1
    assert els[0].n == 5


def test_allowance_typed_as_a_whole_number_is_read_as_a_percentage(tmp_path):
    rows = [dict(element_id="E1", element="pick", station="1", cycle=1,
                 observed_time_s="4.0", rating="1.00", allowance_pct="15",
                 predecessors="")]
    els = load_observations(_write(tmp_path, rows))
    assert els[0].allowance_pct == pytest.approx(0.15)


def test_rating_that_changes_midway_is_an_error(tmp_path):
    rows = [
        dict(element_id="E1", element="pick", station="1", cycle=1,
             observed_time_s="4.0", rating="1.00", allowance_pct="0.15",
             predecessors=""),
        dict(element_id="E1", element="pick", station="1", cycle=2,
             observed_time_s="4.2", rating="1.15", allowance_pct="0.15",
             predecessors=""),
    ]
    with pytest.raises(ValueError, match="rating"):
        load_observations(_write(tmp_path, rows))


def test_missing_column_names_the_column(tmp_path):
    rows = [dict(element_id="E1", element="pick", cycle=1,
                 observed_time_s="4.0")]
    with pytest.raises(ValueError, match="station"):
        load_observations(_write(tmp_path, rows))


def test_non_numeric_time_names_the_line(tmp_path):
    rows = [dict(element_id="E1", element="pick", station="1", cycle=1,
                 observed_time_s="about four", rating="1.00",
                 allowance_pct="0.15", predecessors="")]
    with pytest.raises(ValueError, match="line 2"):
        load_observations(_write(tmp_path, rows))


def test_negative_time_rejected(tmp_path):
    rows = [dict(element_id="E1", element="pick", station="1", cycle=1,
                 observed_time_s="-3", rating="1.00", allowance_pct="0.15",
                 predecessors="")]
    with pytest.raises(ValueError, match="positive"):
        load_observations(_write(tmp_path, rows))


def test_the_shipped_example_sheet_still_parses_and_balances():
    root = Path(__file__).resolve().parents[1]
    els = load_observations(root / "data" / "EXAMPLE_observations_SYNTHETIC.csv")
    res = analyse(els)
    bal = summarise(res, available_time_s=450 * 60, demand_units=1200)
    assert bal.n_stations == 4
    assert bal.meets_takt is False  # station 2 is over takt; that is the finding
    assert any("exceeds takt" in w for w in bal.warnings)
