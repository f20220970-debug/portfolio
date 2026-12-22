# I/O list — conveyor inspect-and-reject station

Addresses follow the OpenPLC convention: `%IX` discrete input, `%QX` discrete output,
`%MD` retained memory double word.

## Discrete inputs

| Address | Tag | Field device | State at rest | Fail-safe reasoning |
|---|---|---|---|---|
| `%IX0.0` | `IN_StartPB` | Start pushbutton, NO | 0 | A broken wire cannot start the line. |
| `%IX0.1` | `IN_StopPB` | Stop pushbutton, **NC** | 1 | A broken wire reads 0 and stops the line. |
| `%IX0.2` | `IN_EStopOK` | E-stop string, **NC** through the safety relay | 1 | Loss of the string is indistinguishable from a pressed E-stop. That is the point. |
| `%IX0.3` | `IN_ResetPB` | Reset pushbutton, NO | 0 | Reset must be a deliberate act, never a level that can stick on. |
| `%IX0.4` | `IN_PE_Inspect` | Photoelectric eye at the inspection window | 0 | 1 = part present. |
| `%IX0.5` | `IN_PE_Reject` | Photoelectric eye at the reject station | 0 | 1 = part present. |
| `%IX0.6` | `IN_RejectFlag` | Latched verdict from the gauge/vision head | 0 | 1 = part failed inspection. |
| `%IX0.7` | `IN_AirOK` | Air pressure switch, **NC** on healthy pressure | 1 | Low air cannot be allowed to look like good air. |
| `%IX1.0` | `IN_MotorOK` | Drive fault contact / overload, **NC** | 1 | Contactor drop-out reads as a fault. |
| `%IX1.1` | `IN_CylExtended` | Reed switch, reject cylinder extended | 0 | Proves the stroke happened. |
| `%IX1.2` | `IN_CylRetracted` | Reed switch, reject cylinder home | 1 | Proves the cylinder is clear of the belt. |

## Discrete outputs

| Address | Tag | Field device |
|---|---|---|
| `%QX0.0` | `OUT_ConveyorRun` | Conveyor motor contactor / drive run command |
| `%QX0.1` | `OUT_RejectSol` | Reject cylinder solenoid, single-acting, spring return |
| `%QX0.2` | `OUT_LampRun` | Stack light, green |
| `%QX0.3` | `OUT_LampFault` | Stack light, red |
| `%QX0.4` | `OUT_LampReady` | Stack light, amber — healthy but stopped |

## Memory

| Address | Tag | Meaning |
|---|---|---|
| `%MD100` | `CNT_Total` | Parts seen at the reject eye |
| `%MD101` | `CNT_Reject` | Parts rejected |
| `%MD102` | `FAULT_CODE` | Active fault reason code, 0 when healthy |

## Fault reason codes

These are the same codes the downtime log and the Pareto consume, so a stoppage on the
floor and a line on the Pareto are the same object.

| Code | Name | Raised when |
|---|---|---|
| 0 | `NONE` | Healthy |
| 10 | `ESTOP` | E-stop string open |
| 20 | `MOTOR_FAULT` | Drive fault / overload contact open |
| 30 | `AIR_LOW` | Air pressure switch open |
| 40 | `JAM_INSPECT` | Inspection eye blocked longer than `T_JAM` |
| 50 | `CYL_NO_EXTEND` | Extend commanded, extended switch not made within `T_STROKE` |
| 60 | `CYL_NO_RETRACT` | Extend released, home switch not made within `T_STROKE` |
| 70 | `CYL_NOT_HOME` | Cylinder off home while the belt is asked to run |
| 80 | `CYL_SENSOR_CONFLICT` | Both cylinder end switches made at once |

## Why the NC choices matter

Every safety-relevant input in this list is normally closed and reads `1` when healthy:
stop, E-stop, air, motor. A cut wire, a pulled connector or a dead sensor all present as
`0`, which is the same thing as the hazard. The two photo-eyes and the reject verdict are
normally open because a failed-open eye should mean "no part", not "part forever" — a
failed-open eye is caught instead by the jam timer, which is why `T_JAM` exists.
