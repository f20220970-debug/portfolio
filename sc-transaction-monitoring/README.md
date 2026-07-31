# Transaction Monitoring: Catching Fraud Inside an Alert Budget

**[Live demo](https://f20220970-debug.github.io/sc-transaction-monitoring/)**: move the alert budget and see what the team would catch.

## In 30 seconds
- A fraud model judged the way a monitoring team actually uses it: **not accuracy, but how much fraud the analysts catch in the alerts they have time to review**.
- On a day the model never saw, the **top 50 alerts contain 47 real frauds**, and **200 alerts catch 62% of the day's fraud** out of 140,021 transactions. The rule a bank usually starts with, flag the largest amounts, finds **zero** in its first 200.
- The validation checks are the point: the model's probabilities were **24× overstated** until recalibrated, a fixed score cut-off produced **417 alerts instead of 200** the next day, and three input features drifted past the investigate threshold within 24 hours.

> **Real data, used as a stand-in.** 284,807 real card transactions over two days, 492 confirmed frauds
> (0.17%). Features V1–V28 are anonymised in the source. A bank has the raw fields; the problem shape is the same.

![Results](docs/results.png)

## Why accuracy is the wrong question
Flag nothing and you are **99.85% accurate**. The real constraint is that a monitoring team can review a
fixed number of alerts a day, so the question is: of the alerts we can clear, how many are real?

**Split is by time**: hours 0–17 of day 1 to train, hours 18–23 to choose the model and the threshold,
all of day 2 to report. Nothing from day 2 touches any decision.

## What the team would actually get (day 2, never seen)
| Alerts reviewed | Frauds caught | Alerts that are real fraud | Share of the day's fraud | "Largest amounts" rule |
| --- | --- | --- | --- | --- |
| 50 | 47 | **94%** | 22% | 0 |
| 100 | 83 | 83% | 39% | 0 |
| **200** | **131** | **66%** | **62%** | **0** |
| 400 | 156 | 39% | 74% | 1 |
| 800 | 163 | 20% | 77% | 2 |
| 1,600 | 165 | 10% | 78% | 5 |

Past about 400 alerts the model is scraping: each extra 400 alerts buys roughly 7 more frauds. With a review
cost of 2, 4 or 8 per alert, the net-saving optimum sits at **400 alerts a day** in all three cases, so the
staffing answer is not sensitive to that assumption.

## Model choice
| Model | Chosen on validation | ROC AUC (day 2) | Average precision (day 2) |
| --- | --- | --- | --- |
| Flag the largest amounts | 0.003 | 0.439 | 0.002 |
| **Logistic regression** | **0.712** | 0.922 | 0.612 |
| Gradient boosting | 0.643 | 0.914 | 0.706 |

Logistic regression won on validation and is what the results above use. **Gradient boosting scored higher on
day 2** (0.706 vs 0.612), which is worth saying plainly: with only 64 frauds in the validation window, model
selection is noisy, and a fair comparison needs more than two days of data. The simpler model is also the one
a validation team can actually challenge, which counts for something in a bank.

## The validation findings
**1. The probabilities were not probabilities.** Class weighting makes the model rank well but badly
overstate risk: the top decile predicted **3,143 frauds per 10,000** where the true rate was **129**, a 24×
overstatement. Isotonic recalibration fitted on validation brings that to **160 vs 129**. Ranking is
essentially unchanged, so alerting still works, but any downstream use of the number as a probability would
have been wrong.

**2. A fixed cut-off does not hold.** A score threshold set on validation to produce 200 alerts a day
produced **417** on day 2. The fix is to rank and take the top N, not to freeze a number.

**3. The inputs moved within 24 hours.** Population stability index on the score is **0.18** (the watch zone).
Three features are past 1.0, far beyond the 0.25 investigate line. On two days of data this is as likely to
be daily rhythm as genuine drift, which is exactly why monitoring runs continuously rather than once.

## Run it
```bash
pip install -r requirements.txt
python src/get_data.py    # ~98 MB
python run.py             # everything above -> results/
python src/plot.py        # -> docs/results.png
pytest -q                 # 4 tests: alert counting, drift index, calibration, budget capping
```

## Limitations and next steps
- **Two days of data.** Model selection, drift and stability all need months before the numbers mean much.
- The features are anonymised, so there is no narrative reason an alert fired. A real deployment needs
  reason codes an analyst can act on, which is also a regulatory expectation.
- Review cost and the value of a missed fraud are inputs, not data.
- Next: reason codes per alert, a champion/challenger set-up so a new model runs alongside the live one
  before replacing it, and a fairness review across customer segments before anything goes live.

Built by Pavitra Seth (BITS Pilani).
