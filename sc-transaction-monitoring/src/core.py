"""Transaction monitoring: catching card fraud inside a fixed alert budget.

Data: 284,807 real card transactions over two days, 492 of them confirmed fraud (0.17%). Features V1-V28 are
anonymised (PCA) in the source data; Amount and Time are raw. A bank's own data would have the raw fields,
but the problem shape is the same.

The framing that matters: a monitoring team can only review so many alerts a day. So the question is never
"what is the model's accuracy" (99.83% by predicting nothing) but "of the 200 alerts my analysts can clear
today, how many are real fraud, and how much fraud value did I stop?"

Split is by TIME: day 1 to learn, day 2 to test. Shuffling the rows would leak the future into the past.
"""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FEATURES = [f"V{i}" for i in range(1, 29)] + ["log_amount", "hour"]


def load():
    d = pd.read_csv(ROOT / "data" / "creditcard.csv")
    d["day"] = (d.Time // (24 * 3600)).astype(int)
    d["hour"] = (d.Time // 3600) % 24
    d["log_amount"] = np.log1p(d.Amount)
    return d


def time_split(d):
    return d[d.day == 0].copy(), d[d.day == 1].copy()


@dataclass
class Costs:
    """ASSUMPTIONS, not data. Both are inputs you can change in results/ and the workbook."""
    review_cost: float = 4.0          # analyst time to clear one alert
    miss_multiplier: float = 1.0      # a missed fraud costs its amount (plus write-off/goodwill in reality)


def alert_table(y, score, amount, budgets, costs: Costs = Costs()):
    """For each daily alert budget: how many frauds are caught, what share of alerts are real,
    how much fraud value is stopped, and the net saving after review cost."""
    order = np.argsort(-score)
    y, amount = np.asarray(y)[order], np.asarray(amount)[order]
    total_fraud, total_value = y.sum(), amount[y == 1].sum()
    rows = []
    for k in budgets:
        k = min(k, len(y))
        hit = y[:k]
        caught, value = int(hit.sum()), float(amount[:k][hit == 1].sum())
        rows.append({"alerts_reviewed": k, "frauds_caught": caught,
                     "pct_of_frauds_caught": round(100 * caught / total_fraud, 1),
                     "precision_pct": round(100 * caught / k, 1),
                     "alerts_per_fraud_found": round(k / caught, 1) if caught else np.nan,
                     "fraud_value_stopped": round(value, 2),
                     "pct_of_fraud_value": round(100 * value / total_value, 1),
                     "net_saving": round(value * costs.miss_multiplier - k * costs.review_cost, 2)})
    return pd.DataFrame(rows)


def psi(expected, actual, bins=10):
    """Population Stability Index: how far today's score distribution has moved from the reference.
    Banking convention: <0.10 stable, 0.10-0.25 watch, >0.25 investigate."""
    cuts = np.quantile(expected, np.linspace(0, 1, bins + 1))
    cuts[0], cuts[-1] = -np.inf, np.inf
    e = np.histogram(expected, cuts)[0] / len(expected)
    a = np.histogram(actual, cuts)[0] / len(actual)
    e, a = np.clip(e, 1e-6, None), np.clip(a, 1e-6, None)
    return float(((a - e) * np.log(a / e)).sum())


def calibration(y, p, bins=10):
    """Do predicted probabilities mean what they say? Grouped by predicted risk."""
    q = pd.qcut(p, bins, labels=False, duplicates="drop")
    t = pd.DataFrame({"y": y, "p": p, "q": q}).groupby("q").agg(
        n=("y", "size"), predicted=("p", "mean"), actual=("y", "mean"))
    t["predicted_per_10k"] = (1e4 * t.predicted).round(1)
    t["actual_per_10k"] = (1e4 * t.actual).round(1)
    return t[["n", "predicted_per_10k", "actual_per_10k"]]
