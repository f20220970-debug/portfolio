import numpy as np
import pandas as pd

from core import Costs, alert_table, calibration, psi


def test_alert_table_counts_correctly():
    # scores put the two frauds at ranks 1 and 3
    y = np.array([1, 0, 1, 0, 0]); s = np.array([.9, .8, .7, .6, .5]); amt = np.array([100., 1, 50., 1, 1])
    t = alert_table(y, s, amt, [1, 3, 5], Costs(review_cost=2.0))
    assert list(t.frauds_caught) == [1, 2, 2]
    assert t.precision_pct.iloc[0] == 100.0
    assert t.fraud_value_stopped.iloc[1] == 150.0
    assert t.net_saving.iloc[0] == 100.0 - 2.0


def test_psi_is_zero_for_the_same_distribution_and_grows_when_it_shifts():
    rng = np.random.default_rng(0)
    a = rng.normal(size=20000)
    assert psi(a, rng.normal(size=20000)) < 0.02
    assert psi(a, rng.normal(loc=1.0, size=20000)) > 0.25


def test_calibration_matches_when_the_model_is_honest():
    rng = np.random.default_rng(1)
    p = rng.uniform(0, 0.5, 40000)
    y = (rng.random(40000) < p).astype(int)
    c = calibration(y, p)
    assert abs(c.predicted_per_10k.iloc[-1] - c.actual_per_10k.iloc[-1]) < c.predicted_per_10k.iloc[-1] * 0.15


def test_budget_larger_than_the_data_is_capped():
    y = np.array([1, 0]); s = np.array([.9, .1]); amt = np.array([10., 1.])
    t = alert_table(y, s, amt, [100])
    assert t.alerts_reviewed.iloc[0] == 2
