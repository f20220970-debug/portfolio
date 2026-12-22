# Fault matrix — detection, recovery, tuning

One row per reason code. "Detected by" is the thing in the program that actually
raises it, so a maintainer reading this knows which input to put a meter on.

| Code | Name | Detected by | Line response | Clears when | Typical real cause |
|---|---|---|---|---|---|
| 10 | `ESTOP` | `IN_EStopOK` low | Immediate drop of conveyor and solenoid | String closed **and** reset pressed | Button pressed, gate open, relay dropped, cut wire |
| 20 | `MOTOR_FAULT` | `IN_MotorOK` low | Immediate drop | Contact remade and reset | Overload trip, drive fault, contactor dropped out |
| 30 | `AIR_LOW` | `IN_AirOK` low | Immediate drop | Pressure restored and reset | Compressor cycling, leak, hose kicked off |
| 40 | `JAM_INSPECT` | `TmrJam` reaching `T_JAM` with the eye blocked | Drop, fault lamp | Eye clear and reset | Part stuck, two parts overlapped, eye fouled or misaligned |
| 50 | `CYL_NO_EXTEND` | `TmrStroke` expiring in `RJ_EXTEND` | Drop mid-stroke, solenoid released | Cylinder home and reset | Low air, sticking cylinder, reed switch dead or out of position |
| 60 | `CYL_NO_RETRACT` | `TmrStroke` expiring in `RJ_RETRACT` | Drop | Cylinder home and reset | Broken return spring, binding rod, home reed switch dead |
| 70 | `CYL_NOT_HOME` | Cylinder off home while running with no stroke in progress | Drop | Cylinder home and reset | Cylinder drifted out, reed switch stuck on, solenoid leaking |
| 80 | `CYL_SENSOR_CONFLICT` | Both end switches made in the same scan | Drop, before any stroke can start | Only one switch made, then reset | Reed switch welded on, switch adjusted into the rod's path, shorted cable |

## Why 80 exists

The rod cannot be at both ends of its stroke. If both switches read made, one of
them is lying.

Without this check the failure is silent and expensive. A welded extended switch
means `RJ_EXTEND` sees its confirmation immediately, `RJ_DWELL` times out
normally, `RJ_RETRACT` sees home immediately — and the sequence completes in
about 200 ms with the rod never moving. `CNT_Reject` increments for a part that
was never pushed off, so a reject that did not happen is counted as one that
did, and the bad part goes downstream with the good ones. Nothing on the line
looks wrong.

This was found by testing the stuck-sensor case after the program was written,
not by designing for it. `test_both_cylinder_sensors_made_at_once_is_a_fault`
is the reproduction.

## Diagnosing a 50 against a 60

Both are the stroke timer expiring, and both usually get called "the reject is
broken". They are different jobs.

- **50 `CYL_NO_EXTEND`** — the solenoid was energised and the extended switch
  never made. Either the cylinder did not move (air, binding) or it moved and
  the switch did not see it. Check pressure at the valve first, because low air
  shows up here before it shows up on the pressure switch when the switch is set
  low.
- **60 `CYL_NO_RETRACT`** — the solenoid was released and the home switch never
  made. The cylinder is single-acting, so retract is the spring's job. This one
  is a mechanical fault far more often than an electrical one.

A 50 that comes and goes with temperature is usually a reed switch on the edge
of its band. A 60 that gets worse through the shift is a spring or a seal.

## Why 70 is separate from 60

`CYL_NO_RETRACT` can only be raised while a reject stroke is running.
`CYL_NOT_HOME` catches the cylinder being off home at any other time — drifted
out while stopped, pushed out by a leaking valve, or a reed switch stuck on so
the program believes the cylinder is somewhere it is not. Without 70, that
cylinder sits in the path of the belt with the program perfectly happy.

## Tuning constants

| Constant | Default | Too short | Too long |
|---|---|---|---|
| `T_JAM` | 3000 ms | Line faults on long parts or at slow belt speed | Jam becomes a pile-up before anyone is told |
| `T_STROKE` | 500 ms | Nuisance 50s and 60s on a cold or slow cylinder | A genuinely stuck cylinder is tolerated for too long |
| `T_DWELL` | 200 ms | Part not fully cleared before the cylinder releases | Throughput ceiling: every reject costs this |

`T_JAM` is the one that gets changed on the floor. Set it from the longest
legitimate part shadow at the **slowest** belt speed the line ever runs at, plus
margin — not from the speed it happens to be running at when you set it. Most
nuisance jam faults are a `T_JAM` set at normal speed on a line that sometimes
runs slow.

## What this program does not do

- It is not a safety function. `IN_EStopOK` is read-only visibility of a
  hardware safety relay; the relay drops the contactor and the dump valve
  whatever this program thinks.
- It does not log faults to disk. `FAULT_CODE` is a live word. The downtime log
  in `out/` comes from the simulator, not from the PLC.
- It handles one reject station. Two stations in series need the verdict latch
  carried with the part, which this does not do.
