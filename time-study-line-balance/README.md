# Time study and line balance

Stopwatch time study taken through to a standard time, then a takt comparison, a
Yamazumi chart and a precedence-respecting rebalance.

**The data has to be yours.** `data/EXAMPLE_observations_SYNTHETIC.csv` is
generated, labelled as generated in every row, and exists only so the code has
something to run against. A time study is an observation. Numbers that were not
observed are not a time study, and the first interview question about method
will find that out. Fill `data/observations_template.csv` at the line.

---

## What it does that a spreadsheet usually does not

**It tells you whether you timed enough cycles.** Required sample size is
`n = (z·s / (k·x̄))²`. The study prints the required `n` beside the observed `n`
and marks every element that falls short. On the shipped example two elements
out of eight are short — one needs 80 cycles for ±5% at 95% confidence against
the 12 that were timed. That is the normal outcome of a first study and it is
worth knowing before anyone sets a standard.

**It refuses to average an element that is not one element.** Coefficient of
variation above about 0.25 usually means two methods, an operator still learning
the job, or an element boundary the observer cannot see consistently. Averaging
it produces a standard nobody can hit. The study says so by name.

**It makes you say which allowance basis you used.** `ST = NT × (1 + A)` and
`ST = NT / (1 − A)` are both in use and they do not agree — about 2% apart at a
15% allowance, about 10% apart at 30%. Both are implemented, the basis is
printed with the result, and nothing has to be guessed later.

**The rebalance is allowed to fail.** It uses Ranked Positional Weight, reports
the theoretical minimum station count beside its own answer, and says plainly
when it found nothing better. An element longer than takt raises instead of
returning a plausible-looking assignment, because the real answer there is to
split the element or change the method.

## Run it

```bash
python -m pytest tests/ -q          # 33 tests

python -m tms.cli study   --obs data/EXAMPLE_observations_SYNTHETIC.csv
python -m tms.cli balance --obs data/EXAMPLE_observations_SYNTHETIC.csv \
                          --demand 1200 --minutes 450 --out out
```

`--minutes` is **scheduled run time**, breaks and planned changeovers already
removed. Using gross shift length is the commonest way a takt number comes out
optimistic.

## What the example run says

```
  Takt                   22.50 s
  Total work content     84.91 s
  Stations                   4  (theoretical minimum 4)
  Bottleneck           station 2 at 25.97 s
  Line efficiency         81.7%
  Balance loss            18.3%
  Meets takt           NO
  Output per shift        1040 units

      1   12.06s  idle 10.44s  ################
      2   25.97s  idle  0.00s  ###################################
      3   22.19s  idle  0.31s  ##############################
      4   24.68s  idle  0.00s  #################################

  ! station 2 at 26.0s exceeds takt 22.5s
  ! balance computed from elements with inadequate sample size: E4, E6
```

Demand is 1200, the line can make 1040. Station 1 is idle 10.4 s of every 22.5 s
while station 2 is over takt — 18.3% balance loss with the work sitting in the
wrong places. The rebalance is then tried and **does not help**: the precedence
chain is strictly linear, so no reshuffle fits E3 (16.1 s) and E4 (9.9 s) into
one 22.5 s station, and the tool says so rather than inventing an improvement.
That points at the real move, which is splitting E3 or changing its method —
not moving people around.

## Output

`out/yamazumi_before.png`, `yamazumi_after.png`, `yamazumi_before_after.png`.

## Columns in the observation sheet

| Column | Meaning |
|---|---|
| `element_id` | Short code, e.g. `E3`. Repeats on every cycle of that element |
| `element` | What the operator actually does |
| `station` | Where it is done today |
| `cycle` | 1, 2, 3 … one row per timed cycle |
| `observed_time_s` | The stopwatch reading |
| `rating` | Pace against normal, 1.00 = normal. Above 1.00 is faster than normal |
| `allowance_pct` | 0.15, or 15 — both are read as 15% |
| `predecessors` | `;`-separated element ids that must come first. Blank if none |
| `notes` | Anything odd about that cycle. Not read by the code, read by you |

The loader rejects a sheet where the same element carries two different ratings
or sits on two different stations, because that silently changes the answer.

## How to actually run the study

1. Watch the job once without a stopwatch and write the element boundaries down.
   A boundary has to be something you can see and hear the same way every time —
   a part touching down, a lid closing. If you cannot call it consistently, it is
   not a boundary.
2. Time **at least 10 cycles**, more if the element is short or variable. Run the
   study, read the required `n` column, go back and time more where it says so.
3. Rate the pace while you time it, not afterwards. If a second observer is
   available, rate independently and compare before looking at each other's
   numbers.
4. Record what went wrong in `notes`. An element with a 0.4 CV is usually two
   different methods, and the note is what tells you which.
5. Make the change, then **re-time it**. A time study with no after is a
   description, not an improvement.
