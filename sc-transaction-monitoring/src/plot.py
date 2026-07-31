"""python src/plot.py -> docs/results.png"""
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

R = Path(__file__).resolve().parents[1] / "results"
D = Path(__file__).resolve().parents[1] / "docs"
at, base = pd.read_csv(R / "alert_budget.csv"), pd.read_csv(R / "alert_budget_baseline.csv")
cb, ca = pd.read_csv(R / "calibration_before.csv"), pd.read_csv(R / "calibration_after.csv")
psi = pd.read_csv(R / "feature_drift_psi.csv", index_col=0).iloc[:, 0].head(8)
fig, ax = plt.subplots(1, 4, figsize=(20, 4.6))

ax[0].plot(at.alerts_reviewed, at.pct_of_frauds_caught, "o-", color="#1f4e79", label="monitoring model")
ax[0].plot(base.alerts_reviewed, base.pct_of_frauds_caught, "s--", color="#9aa5b1", label="flag the largest amounts")
ax[0].set_xscale("log"); ax[0].set_xlabel("alerts an analyst team reviews that day")
ax[0].set_ylabel("% of the day's fraud caught"); ax[0].legend(); ax[0].grid(alpha=.3)
ax[0].set_title("1. Fraud caught within the alert budget")

ax[1].plot(at.alerts_reviewed, at.precision_pct, "o-", color="#2e7d32")
ax[1].set_xscale("log"); ax[1].set_xlabel("alerts reviewed"); ax[1].set_ylabel("% of alerts that are real fraud")
ax[1].grid(alpha=.3); ax[1].set_title("2. How much analyst time is wasted")

x = range(len(cb))
ax[2].plot(x, cb.predicted_per_10k, "o--", color="#c2410c", label="predicted, before")
ax[2].plot(x, ca.predicted_per_10k, "o-", color="#2e7d32", label="predicted, after fix")
ax[2].plot(x, cb.actual_per_10k, "k-", lw=2, label="actual")
ax[2].set_yscale("symlog"); ax[2].set_xlabel("risk decile"); ax[2].set_ylabel("frauds per 10,000 (log)")
ax[2].legend(fontsize=8); ax[2].set_title("3. The model's probabilities were wrong")

ax[3].barh(psi.index[::-1], psi.values[::-1], color=["#c2410c" if v > .25 else "#e8a33d" if v > .1 else "#9aa5b1" for v in psi.values[::-1]])
ax[3].axvline(.25, color="k", ls="--", lw=.9); ax[3].axvline(.1, color="k", ls=":", lw=.9)
ax[3].set_xlabel("population stability index (>0.25 = investigate)")
ax[3].set_title("4. What moved between day 1 and day 2")
plt.tight_layout(); plt.savefig(D / "results.png", dpi=130); print("saved")
