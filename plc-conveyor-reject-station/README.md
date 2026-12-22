# Conveyor inspect-and-reject station — PLC logic, soft-PLC tests, OEE

A working control program for a conveyor with an inspection window and a
pneumatic reject station, written in IEC 61131-3 Structured Text for OpenPLC,
plus a scan-cycle model of the same program so the interlocks can be tested
without hardware, plus the OEE and Pareto analysis that the program's own fault
codes feed.

**The honest scope.** The ST runs on a PLC. Everything else here runs on a
laptop. No part of this has been commissioned on plant hardware, and the shift
log in `out/` is simulated, not measured. Said plainly because a control program
that has never seen a real sensor is worth something, and pretending otherwise
is worth nothing.

---

## Why it is built this way

Three things were worth getting right, and each one is a decision you can argue
with:

**Faults are coded in the program, not written on a clipboard.** `FAULT_CODE` is
a reason code the PLC sets. The downtime log, the Pareto and the OEE reading all
consume that same integer. A stoppage on the machine and a bar on the chart are
the same object, with no translation step in between where the reason quietly
becomes "misc".

**The first cause wins.** When three things go wrong in the same scan, the
program latches the first one in severity order and will not overwrite it.
What a maintainer needs is the cause, not the cascade behind it.

**Stop is not a fault.** The stop button returns the line to `READY`, not to
`FAULTED`. Folding stop into the safety word makes every normal stop demand a
reset, and a crew that presses reset forty times a shift is a crew that will
press it through a real fault without reading the lamp. This was a genuine bug
in the first draft — `test_stop_button_returns_to_ready_not_faulted` exists
because of it.

---

## Layout

```
st/conveyor_reject.st     the PLC program (OpenPLC / MatIEC)
sim/softplc.py            scan-cycle model of that program, section for section
sim/scenarios.py          field devices: a cylinder that takes time and can stick
sim/shift.py              simulated run with fault injection -> downtime log
analysis/oee.py           availability, performance, quality, MTBF/MTTR, Pareto
analysis/report.py        CLI: numbers + two charts
docs/io_list.md           I/O assignment and the NC/NO reasoning
docs/sequence.md          states, permissives, reject stroke, timers
docs/fault_matrix.md      detection, recovery, tuning, and how to tell 50 from 60
tests/                    47 tests
```

## Run it

```bash
python -m pytest tests/ -q                    # 47 tests

cd sim && PYTHONPATH=. python shift.py --minutes 480 --seed 11 --out ../out
cd .. && python -m analysis.report            # numbers + charts into out/
```

## What a simulated 8-hour shift looks like

```
  Availability     77.5%
  Performance      77.4%
  Quality          96.0%
  OEE              57.6%
  Downtime        107.8 min over 78 stoppages
  MTBF              4.8 min        MTTR    1.4 min

  code               n      min    share     cum
  JAM_INSPECT       66     53.4    49.5%   49.5%
  AIR_LOW            5     27.1    25.1%   74.6%
  CYL_NO_EXTEND      5     13.9    12.9%   87.5%
  MOTOR_FAULT        2     13.4    12.5%  100.0%

  Fixing 3 of 4 reason codes recovers 88% of downtime, 94 min.
```

The shape is the point. `JAM_INSPECT` is half the lost time and `AIR_LOW` is a
quarter of it off five occurrences — and those two have completely different
fixes. Jams are a sensor-and-timing problem you solve at the line; five air
events totalling 27 minutes is a compressor or a leak, and nobody at the line
can fix it. A Pareto ordered by **occurrence count** would have put jams first
and buried air at the bottom, which is the commonest way a Pareto sends a team
after the wrong problem. `test_pareto_orders_by_minutes_lost_not_by_occurrence_count`
pins that behaviour down.

## Loading it into OpenPLC

1. Install **OpenPLC Editor** from <https://autonomylogic.com/docs/>.
2. New project, add a POU, type **Program**, language **ST**.
3. Paste everything in `st/conveyor_reject.st` **above** the `CONFIGURATION`
   block into the POU body, and declare the variables from the `VAR` sections in
   the editor's variable grid (the editor keeps declarations in a table rather
   than in the text).
4. Add a task at 20 ms and bind the program instance to it.
5. Compile. Use **Simulation** to force inputs and watch the state word, or push
   it to an OpenPLC Runtime on a Raspberry Pi with real I/O.

The scan interval matters. `test_behaviour_is_stable_across_scan_times` runs the
model at 10, 20 and 50 ms to prove the sequence does not depend on a particular
rate, but the timer constants are in milliseconds and assume a scan well under
`T_DWELL`.

## Verified in the simulator

The ST was built and run in Autonomy Edge (OpenPLC Editor Web) at a 20 ms scan,
and the fault paths below were exercised by forcing inputs against the live
debugger. One row per reason code, so there is no doubt about which were
actually driven and which rest on the test suite alone.

| Code | Name | Driven in the simulator | Observed |
|---|---|---|---|
| 10 | `ESTOP` | yes | Conveyor FALSE within a scan, `FAULT_CODE` 10, latched |
| 20 | `MOTOR_FAULT` | no | Test suite only |
| 30 | `AIR_LOW` | no | Test suite only |
| 40 | `JAM_INSPECT` | yes | Raised at roughly 3.2 s blocked; 2 s blocked raised nothing |
| 50 | `CYL_NO_EXTEND` | yes | Raised at roughly 0.6 s with the extended switch held off |
| 60 | `CYL_NO_RETRACT` | no | Test suite only |
| 70 | `CYL_NOT_HOME` | yes | Raised with the cylinder off home while idle |
| 80 | `CYL_SENSOR_CONFLICT` | yes | Both end switches forced TRUE → `FAULT_CODE` 80, `State` 0 |

Sequence checks driven alongside them:

| Check | Observed |
|---|---|
| Reset, then start | `State` 0 → 1 → 2, conveyor TRUE |
| Reset with the E-stop still open | No change — reset is not a second start button |
| E-stop closed, then reset | `State` 1; does not self-start |
| Reset with both cylinder switches still made | `FAULT_CODE` stays 80, `State` stays 0, held and released |
| Full reject stroke | `CNT_Reject` 0 through extend, dwell and retract; 1 only once the rod is home |
| Full reject stroke | No false 80 at any point in a healthy stroke |

The last two needed `T_STROKE` raised to 120 s for the run, because 500 ms is
faster than the rod can be driven by hand. It is back at `T#500ms` in the
repository and in the saved project.

### What this run does and does not show

- **This is a browser simulator, not a PLC.** The build produces
  `simulator.wasm`. Nothing here has run on hardware or driven a real output.
- **The two implementations are not independent.** The ST and the scan-cycle
  model in `sim/` were written from the same spec by the same author. Their
  agreeing shows the ST was translated faithfully. It does not show the spec is
  correct — a mistake in the spec would appear identically in both.
- **The timings are approximate.** 3.2 s and 0.6 s include scripted click
  latency and screen refresh. They are consistent with `T_JAM` 3000 ms and
  `T_STROKE` 500 ms; they do not measure them.
- **Three codes were never driven here.** 20 and 30 are single-input faults with
  the same structure as 10, which was driven. 60 needs sensor transitions faster
  than a person can click. All three are covered by the test suite.

### Found after the fact

Testing the stuck-sensor case afterwards exposed a real gap: nothing checked for
both cylinder end switches reading made at once. A welded extended reed switch
would walk the whole reject sequence through with the rod never moving and
increment `CNT_Reject` for a part that was never pushed off — a silent wrong
count, not a stoppage. Fault 80 `CYL_SENSOR_CONFLICT` now catches it before the
sequence can start.

The first version of that fix was wrong in a way the first test did not catch.
Reset was gated on `IN_CylRetracted` alone, which a welded *extended* switch also
satisfies, so the fault cleared for one scan before being re-raised. The reset
branch now also requires `NOT IN_CylExtended`, and
`test_sensor_conflict_cannot_be_reset_away` walks every scan of
the reset pulse rather than sampling the state after it. See
`docs/fault_matrix.md`.

## What is tested

- Powers up faulted; reset alone does not start the conveyor
- E-stop drops the belt within one scan and latches
- Reset with the E-stop still open does nothing
- First cause wins when several faults arrive together
- Tied-down start button cannot restart after a stop or after a fault
- Short blockage is not a jam; ten normal parts do not accumulate into one
- Good part counts and does not fire the cylinder
- Verdict is latched, so a vision head dropping its flag mid-stroke cannot
  abort a reject that is already moving
- Cylinder that will not extend, will not come home, or sits off home while the
  belt runs each raise their own code
- Both end switches made at once is a fault, caught before the stroke can start
- That fault cannot be reset away on any scan while both switches are still made
- Reject counts on a completed stroke, not on the verdict
- Stop mid-stroke drops the solenoid
- Pareto orders by minutes lost; `codes_to_recover` takes the shortest prefix
- Performance over 1.0 is capped **and flagged**, because beating the ideal
  cycle time means the standard is wrong
- The simulation is reproducible from its seed

## Limits

- Not a safety function, and no output here is a safety output.
- One reject station. Two in series need the verdict carried with the part.
- `out/` is simulated. Do not present it as plant performance.
