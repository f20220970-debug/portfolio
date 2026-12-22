"""Tests for the OEE and Pareto maths.

Worked by hand first, then encoded. An OEE routine that is only checked against
its own output is a routine that agrees with itself.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analysis.oee import (  # noqa: E402
    OEEInputs,
    Stoppage,
    codes_to_recover,
    compute_oee,
    pareto,
)


def test_textbook_case_by_hand():
    """Planned 480 min, 60 min down, 1.0 s ideal cycle, 22,000 parts, 440 bad.

    Run time        = 480 - 60                 = 420 min = 25,200 s
    Availability    = 420 / 480                = 0.875
    Performance     = 1.0 x 22,000 / 25,200    = 0.873015...
    Quality         = 21,560 / 22,000          = 0.98
    OEE             = 0.875 x 0.873015 x 0.98  = 0.748560...
    """
    res = compute_oee(
        OEEInputs(
            planned_production_time_s=480 * 60,
            ideal_cycle_time_s=1.0,
            total_count=22_000,
            reject_count=440,
            stoppages=[Stoppage(40, "JAM_INSPECT", 60 * 60)],
        )
    )
    assert res.availability == pytest.approx(0.875)
    assert res.performance == pytest.approx(22_000 / 25_200)
    assert res.quality == pytest.approx(0.98)
    assert res.oee == pytest.approx(0.875 * (22_000 / 25_200) * 0.98)
    assert res.good_count == 21_560


def test_oee_is_the_product_of_its_three_factors():
    res = compute_oee(
        OEEInputs(3600, 2.0, 1500, 50, [Stoppage(40, "JAM_INSPECT", 300)])
    )
    assert res.oee == pytest.approx(res.availability * res.performance * res.quality)


def test_mtbf_and_mttr():
    stops = [
        Stoppage(40, "JAM_INSPECT", 60),
        Stoppage(40, "JAM_INSPECT", 120),
        Stoppage(30, "AIR_LOW", 180),
    ]
    res = compute_oee(OEEInputs(3600, 1.0, 3000, 0, stops))
    assert res.run_time_s == 3600 - 360
    assert res.mtbf_s == pytest.approx((3600 - 360) / 3)
    assert res.mttr_s == pytest.approx(360 / 3)


def test_no_failures_gives_no_mtbf_rather_than_infinity():
    res = compute_oee(OEEInputs(3600, 1.0, 3000, 0, []))
    assert res.mtbf_s is None
    assert res.mttr_s is None
    assert res.availability == 1.0


def test_performance_over_one_is_capped_but_flagged():
    """Beating the ideal cycle time means the standard is wrong. Clamping it
    silently is how a bad standard survives for years."""
    res = compute_oee(OEEInputs(3600, 2.0, 3000, 0, []))
    assert res.performance == 1.0
    assert res.performance_uncapped > 1.0
    assert res.performance_was_capped
    assert any("capped" in n for n in res.notes)


def test_zero_parts_does_not_divide_by_zero():
    res = compute_oee(OEEInputs(3600, 1.0, 0, 0, [Stoppage(10, "ESTOP", 600)]))
    assert res.oee == 0.0
    assert res.quality == 0.0
    assert any("no parts" in n for n in res.notes)


def test_downtime_exceeding_the_shift_is_an_error_not_a_negative_oee():
    with pytest.raises(ValueError, match="shift boundaries"):
        compute_oee(OEEInputs(600, 1.0, 100, 0, [Stoppage(10, "ESTOP", 900)]))


def test_rejects_cannot_exceed_total():
    with pytest.raises(ValueError):
        OEEInputs(3600, 1.0, 100, 101, [])


# ------------------------------------------------------------------ Pareto


def test_pareto_orders_by_minutes_lost_not_by_occurrence_count():
    """Twenty four-second nuisance trips are not the shift. One twenty-minute
    stoppage is. Counting occurrences puts them the wrong way round."""
    stops = [Stoppage(40, "JAM_INSPECT", 4) for _ in range(20)]
    stops += [Stoppage(30, "AIR_LOW", 1200)]
    rows = pareto(stops)
    assert rows[0].name == "AIR_LOW"
    assert rows[0].occurrences == 1
    assert rows[1].name == "JAM_INSPECT"
    assert rows[1].occurrences == 20


def test_pareto_shares_sum_to_one():
    stops = [
        Stoppage(40, "JAM_INSPECT", 100),
        Stoppage(30, "AIR_LOW", 200),
        Stoppage(20, "MOTOR_FAULT", 700),
    ]
    rows = pareto(stops)
    assert sum(r.share for r in rows) == pytest.approx(1.0)
    assert rows[-1].cumulative_share == pytest.approx(1.0)


def test_empty_log_is_an_empty_pareto_not_a_crash():
    assert pareto([]) == []
    assert codes_to_recover([], 0.8) == []


def test_codes_to_recover_takes_the_shortest_prefix():
    stops = [
        Stoppage(40, "JAM_INSPECT", 500),
        Stoppage(30, "AIR_LOW", 300),
        Stoppage(20, "MOTOR_FAULT", 150),
        Stoppage(10, "ESTOP", 50),
    ]
    rows = pareto(stops)
    picked = codes_to_recover(rows, 0.8)
    assert [r.name for r in picked] == ["JAM_INSPECT", "AIR_LOW"]
    assert picked[-1].cumulative_share >= 0.8


def test_target_share_of_one_takes_everything():
    stops = [Stoppage(40, "A", 10), Stoppage(30, "B", 10)]
    assert len(codes_to_recover(pareto(stops), 1.0)) == 2


@pytest.mark.parametrize("bad", [0, -0.1, 1.5])
def test_invalid_target_share_rejected(bad):
    with pytest.raises(ValueError):
        codes_to_recover(pareto([Stoppage(40, "A", 10)]), bad)


# ----------------------------------------------- end-to-end against the PLC


def test_simulated_shift_feeds_the_analysis_without_adjustment():
    """The point of coding faults in the program: a stoppage on the machine and
    a row on the Pareto are the same object, with no translation layer."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))
    from shift import simulate  # noqa: E402

    out = simulate(minutes=30, seed=7)
    stops = [
        Stoppage(s["code"], s["name"], s["duration_s"]) for s in out["stoppages"]
    ]
    res = compute_oee(
        OEEInputs(
            planned_production_time_s=out["elapsed_ms"] / 1000,
            ideal_cycle_time_s=1.0,
            total_count=out["cnt_total"],
            reject_count=out["cnt_reject"],
            stoppages=stops,
        )
    )
    assert 0.0 < res.oee < 1.0
    assert res.downtime_s == pytest.approx(sum(s.duration_s for s in stops))
    rows = pareto(stops)
    assert all(
        rows[i].downtime_s >= rows[i + 1].downtime_s for i in range(len(rows) - 1)
    )


def test_simulation_is_reproducible_from_its_seed():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))
    from shift import simulate  # noqa: E402

    a = simulate(minutes=15, seed=3)
    b = simulate(minutes=15, seed=3)
    assert a["cnt_total"] == b["cnt_total"]
    assert a["stoppages"] == b["stoppages"]
