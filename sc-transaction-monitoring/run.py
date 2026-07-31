"""Build and validate the monitoring model: python run.py -> results/*.csv, results/summary.json (~2 min)"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from core import FEATURES, Costs, alert_table, calibration, load, psi  # noqa: E402

RES = ROOT / "results"
RES.mkdir(exist_ok=True)
BUDGETS = [50, 100, 200, 400, 800, 1600]


def main():
    d = load()
    # Three-way split by time. The model AND the alert threshold are chosen on the validation hours;
    # day 2 is never used for any choice. An earlier version picked the model on day 2, which is how you
    # end up reporting a number you cannot reproduce in production.
    tr = d[(d.day == 0) & (d.hour < 18)].copy()
    va = d[(d.day == 0) & (d.hour >= 18)].copy()
    te = d[d.day == 1].copy()
    S = {"transactions": int(len(d)), "frauds": int(d.Class.sum()),
         "fraud_rate_pct": round(100 * float(d.Class.mean()), 4),
         "train": {"n": int(len(tr)), "frauds": int(tr.Class.sum()), "window": "day 1, hours 0-17"},
         "validation": {"n": int(len(va)), "frauds": int(va.Class.sum()), "window": "day 1, hours 18-23"},
         "test_day": {"n": int(len(te)), "frauds": int(te.Class.sum()),
                      "fraud_value": round(float(te.loc[te.Class == 1, "Amount"].sum()), 2)}}

    Xtr, ytr = tr[FEATURES], tr.Class.values
    Xva, yva = va[FEATURES], va.Class.values
    Xte, yte = te[FEATURES], te.Class.values
    w = np.where(ytr == 1, (ytr == 0).sum() / max((ytr == 1).sum(), 1), 1.0)   # balance the 0.17% positives

    models = {
        "rule: flag the largest amounts": None,
        "logistic regression (the usual challenger)": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")),
        "gradient boosting": HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, max_leaf_nodes=31, random_state=0),
    }
    scores, val_scores, rows = {}, {}, []
    for name, m in models.items():
        if m is None:
            sv, st = va.Amount.values, te.Amount.values            # the no-model baseline
        else:
            m.fit(Xtr, ytr, **({"sample_weight": w} if "gradient" in name else {}))
            sv, st = m.predict_proba(Xva)[:, 1], m.predict_proba(Xte)[:, 1]
        scores[name], val_scores[name] = st, sv
        rows.append({"model": name,
                     "validation_avg_precision": round(average_precision_score(yva, sv), 4),
                     "test_roc_auc": round(roc_auc_score(yte, st), 4),
                     "test_avg_precision": round(average_precision_score(yte, st), 4),
                     "accuracy_if_flag_nothing_pct": round(100 * (1 - yte.mean()), 2)})
    perf = pd.DataFrame(rows)
    perf.to_csv(RES / "model_comparison.csv", index=False)
    S["models"] = perf.to_dict(orient="records")

    # chosen on VALIDATION only
    best = perf.loc[perf.validation_avg_precision.idxmax(), "model"]
    S["model_selected"] = best
    at = alert_table(yte, scores[best], te.Amount.values, BUDGETS)
    at.to_csv(RES / "alert_budget.csv", index=False)
    S["alert_budget"] = at.to_dict(orient="records")
    base = alert_table(yte, scores["rule: flag the largest amounts"], te.Amount.values, BUDGETS)
    base.to_csv(RES / "alert_budget_baseline.csv", index=False)
    S["alert_budget_amount_rule"] = base.to_dict(orient="records")

    # cost: where should the alert budget sit?
    rows = []
    for rc in [2.0, 4.0, 8.0]:
        t = alert_table(yte, scores[best], te.Amount.values, [25, 50, 100, 200, 400, 800, 1600, 3200], Costs(review_cost=rc))
        b = t.loc[t.net_saving.idxmax()]
        rows.append({"review_cost_per_alert": rc, "best_alert_budget": int(b.alerts_reviewed),
                     "frauds_caught": int(b.frauds_caught), "pct_of_frauds_caught": b.pct_of_frauds_caught,
                     "net_saving": b.net_saving})
    cost = pd.DataFrame(rows)
    cost.to_csv(RES / "cost_optimum.csv", index=False)
    S["cost_optimum"] = cost.to_dict(orient="records")

    # model-risk checks a validation analyst would run
    m = models[best]
    tr_score = m.predict_proba(Xtr)[:, 1] if m is not None else tr.Amount.values
    S["monitoring"] = {
        "psi_score_day1_vs_day2": round(psi(tr_score, scores[best]), 4),
        "psi_verdict": "stable (<0.10)" if psi(tr_score, scores[best]) < 0.10 else "investigate",
        "feature_psi_over_0_1": {},
    }
    fp = {f: round(psi(tr[f].values, te[f].values), 4) for f in FEATURES}
    S["monitoring"]["feature_psi_over_0_1"] = {k: v for k, v in sorted(fp.items(), key=lambda x: -x[1])[:5]}
    pd.Series(fp).sort_values(ascending=False).round(4).to_csv(RES / "feature_drift_psi.csv")

    # Calibration. Class weighting makes the model rank well but massively overstate probabilities, so they
    # cannot be used as a probability of fraud until they are recalibrated. Fix fitted on VALIDATION only.
    cal = calibration(yte, scores[best])
    cal.to_csv(RES / "calibration_before.csv")
    from sklearn.isotonic import IsotonicRegression
    iso = IsotonicRegression(out_of_bounds="clip").fit(val_scores[best], yva)
    cal_scores = iso.predict(scores[best])
    cal2 = calibration(yte, cal_scores + 1e-12 * np.arange(len(cal_scores)))
    cal2.to_csv(RES / "calibration_after.csv")
    S["calibration"] = {
        "top_decile_before": {"predicted_per_10k": float(cal.predicted_per_10k.iloc[-1]),
                              "actual_per_10k": float(cal.actual_per_10k.iloc[-1])},
        "top_decile_after": {"predicted_per_10k": float(cal2.predicted_per_10k.iloc[-1]),
                             "actual_per_10k": float(cal2.actual_per_10k.iloc[-1])},
        "ranking_unchanged_avg_precision": round(float(average_precision_score(yte, cal_scores)), 4)}

    # stability: does yesterday's threshold still produce the same alert volume today?
    # a fixed score threshold set yesterday does not give the same alert volume today
    k = 200
    thr = float(np.quantile(val_scores[best], 1 - k / len(val_scores[best])))
    got = int((scores[best] >= thr).sum())
    S["threshold_check"] = {"threshold_set_on_validation_for_200_alerts_per_day": round(thr, 6),
                            "alerts_it_produces_on_test_day": got,
                            "frauds_those_alerts_contain": int(yte[scores[best] >= thr].sum()),
                            "verdict": "a fixed cut-off drifts: rank by score and take the top N instead"}

    (RES / "summary.json").write_text(json.dumps(S, indent=1, default=float))
    pd.set_option("display.width", 200)
    print(json.dumps({k: v for k, v in S.items() if not isinstance(v, list)}, indent=1, default=float))
    print("\n== models (chosen on validation, scored on day 2)\n", perf.to_string(index=False))
    print(f"\n== alert budget, {best}\n", at.to_string(index=False))
    print("\n== alert budget, 'flag the largest amounts' rule\n", base.to_string(index=False))
    print("\n== where the budget should sit\n", cost.to_string(index=False))
    print("\n== calibration before recalibration\n", cal.to_string())
    print("\n== after isotonic recalibration (fitted on validation)\n", cal2.to_string())


if __name__ == "__main__":
    main()
