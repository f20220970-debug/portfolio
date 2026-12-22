# Sequence of operations

## States

```
            power on
               |
               v
         +-----------+   safety OK and reset        +---------+
         |  FAULTED  | ---------------------------> |  READY  |
         +-----------+                              +---------+
               ^                                      |     ^
               | any fault condition                  |     | stop pressed
               |                                      |     | (no fault)
               |                           start pressed    |
               |                            and released    |
               |                                      v     |
               |                                 +-----------+
               +-------------------------------- |  RUNNING  |
                                                 +-----------+
```

There is no path from `FAULTED` straight to `RUNNING`. Clearing a fault returns the
machine to `READY`, and an operator still has to press start. That is deliberate: a line
that restarts itself after a jam clears is a line that restarts while someone's hands are
in it.

## Permissives to run

All of these must be true, every scan, or the conveyor drops out:

1. `IN_EStopOK` — E-stop string closed
2. `IN_StopPB` — stop button not pressed
3. `IN_MotorOK` — no drive fault
4. `IN_AirOK` — air pressure healthy (the station cannot reject without it, so running
   without air just makes bad parts downstream)
5. `IN_CylRetracted` — reject cylinder home and clear of the belt
6. `FAULT_CODE = 0`

## Start, with anti-tie-down

`RUNNING` is entered on the **rising edge** of `IN_StartPB`, not its level. A taped-down
or welded start button therefore cannot hold the machine in run, and cannot restart it
after a stop or a fault. The seal-in is held in software by the state variable, with the
permissives re-evaluated on every scan rather than only at the moment of start.

## Reject sequence

Triggered on the rising edge of `IN_PE_Reject` while `IN_RejectFlag` is high.

```
part arrives at reject eye, verdict = fail
        |
        v
  energise OUT_RejectSol -------------------------- start T_STROKE
        |                                                  |
        | IN_CylExtended made                              | timeout
        v                                                  v
  hold for T_DWELL                                  FAULT 50 CYL_NO_EXTEND
        |
        v
  de-energise OUT_RejectSol ------------------------ start T_STROKE
        |                                                  |
        | IN_CylRetracted made                             | timeout
        v                                                  v
  increment CNT_Reject                              FAULT 60 CYL_NO_RETRACT
```

The cylinder is single-acting with a spring return, so the retract is a *release*, not a
command. The failure that matters is the one where the spring does not bring it home —
hence a timed confirmation on the retract as well as the extend, and hence
`CYL_NOT_HOME` as a separate permissive. A cylinder stuck half out while the belt runs
is the one that wrecks product and guarding.

## Jam detection

`IN_PE_Inspect` blocked continuously for longer than `T_JAM` while running raises
`JAM_INSPECT`. The timer is on *continuous* blockage, so a slow part or a long part does
not trip it and a stream of normal parts never accumulates toward the limit.

`T_JAM` must be set longer than the longest legitimate part shadow at the slowest belt
speed. Set it too tight and the line faults on good product; set it too loose and a jam
runs into a pile-up. This is the single most tuning-sensitive constant in the program.

## Timers

| Constant | Default | Meaning |
|---|---|---|
| `T_JAM` | 3000 ms | Max continuous blockage at the inspection eye |
| `T_STROKE` | 500 ms | Max time for the cylinder to make either end switch |
| `T_DWELL` | 200 ms | Hold at full extend before releasing |

## Counters and yield

`CNT_Total` increments on every rising edge at the reject eye. `CNT_Reject` increments on
a completed reject stroke, not on the verdict — a part is only counted rejected once it
has actually been pushed off. First-pass yield is `(CNT_Total - CNT_Reject) / CNT_Total`.
