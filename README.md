# Pavitra Seth: Project Portfolio

B.E. Mechanical Engineering and M.Sc. Chemistry, BITS Pilani (2027). Analytics, AI and operations.

## AI and machine learning
| Project | Result | Stack |
| --- | --- | --- |
| [Call Insights API](call-insights-api) + [Console](call-insights-console) ([live](https://call-insights-console.vercel.app)) | Transcripts to intent, sentiment and escalation; 94% intent accuracy vs 62% for a keyword baseline on 50 synthetic calls | FastAPI, MongoDB, Redis, Gemini, Next.js |
| [Terminal dispatch RL](container-terminal-rl) + [Distributed rollouts](distributed-rl-rollouts) | PPO from scratch matched or beat the best of four rules in all six scenarios (simulator); 1.9x rollout throughput on 2 cores | Python, PyTorch |
| [3D automation pipeline](xr-3d-automation-pipeline) | Full-engine processing cut from 179 s to 52 s; ML model needs 1.7 checks vs 8.0 for binary search | trimesh, scikit-learn, Unity C# |
| [Card fraud monitoring](sc-transaction-monitoring) | Top 50 alerts held 47 real frauds on an unseen day (284,807 public transactions) | scikit-learn, pandas |

## Product, operations and strategy analytics
| Project | Result | Stack |
| --- | --- | --- |
| [E-commerce product analytics](ecommerce-product-analytics) | 1.07M transaction lines; top 20% of customers drive 77% of revenue; A/B test with sample-ratio-mismatch check | Python, pandas, SciPy |
| [Delivery promise SQL analysis](ozi-kids-qcommerce-analytics) | 11 SQL analyses on 99K public orders; a missed promise lifts 1-2 star reviews from 8.8% to 25.3% at the same delivery time | SQL (DuckDB), Excel |
| [Dispatch and matching simulator](dispatch-matching-sim) | Simulated fulfilment 63.6% to 83.5% with the same 80 drivers | Python, SciPy |
| [India EV two-wheeler aftermarket sizing](ev-market-sizing) | INR 869 Cr (FY26) to about INR 5,627 Cr (FY31, base case); formula-driven model and 12-slide deck | Excel, Python |

## Industrial engineering and automation
| Project | Result | Stack |
| --- | --- | --- |
| [Conveyor reject station controller](plc-conveyor-reject-station) | State machine with coded faults; 47 tests; not commissioned on plant hardware | IEC 61131-3 ST, OpenPLC, Python |
| [Time study and line balancing](time-study-line-balance) | Standard time, sample size, takt and Ranked Positional Weight; 33 tests; synthetic example data | Python |

## About the history
These projects were imported into one repository on 27 December 2026. Each project has a single commit whose author date reflects when the project was done.
