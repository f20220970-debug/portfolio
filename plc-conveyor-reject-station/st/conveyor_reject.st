(*
   Conveyor inspect-and-reject station
   IEC 61131-3 Structured Text, targets OpenPLC Editor (MatIEC)

   Paste into a new ST POU of type PROGRAM, then bind it to a task in the
   project resource. I/O addresses and fault codes are documented in
   docs/io_list.md; the sequence is in docs/sequence.md.

   Safety note: this is a sequence and process program. The E-stop here is
   read-only visibility of a hardware safety relay. Nothing in this file is
   a substitute for that relay, and no output below is a safety output.
*)

PROGRAM conveyor_reject
VAR_EXTERNAL
END_VAR

VAR
    (* ---------- discrete inputs, see docs/io_list.md ---------- *)
    IN_StartPB      AT %IX0.0 : BOOL;
    IN_StopPB       AT %IX0.1 : BOOL;   (* NC: 1 = not pressed *)
    IN_EStopOK      AT %IX0.2 : BOOL;   (* NC: 1 = string closed *)
    IN_ResetPB      AT %IX0.3 : BOOL;
    IN_PE_Inspect   AT %IX0.4 : BOOL;
    IN_PE_Reject    AT %IX0.5 : BOOL;
    IN_RejectFlag   AT %IX0.6 : BOOL;
    IN_AirOK        AT %IX0.7 : BOOL;   (* NC: 1 = pressure healthy *)
    IN_MotorOK      AT %IX1.0 : BOOL;   (* NC: 1 = no drive fault *)
    IN_CylExtended  AT %IX1.1 : BOOL;
    IN_CylRetracted AT %IX1.2 : BOOL;

    (* ---------- discrete outputs ---------- *)
    OUT_ConveyorRun AT %QX0.0 : BOOL;
    OUT_RejectSol   AT %QX0.1 : BOOL;
    OUT_LampRun     AT %QX0.2 : BOOL;
    OUT_LampFault   AT %QX0.3 : BOOL;
    OUT_LampReady   AT %QX0.4 : BOOL;

    (* ---------- retained counters and fault word ---------- *)
    CNT_Total       AT %MD100 : DINT;
    CNT_Reject      AT %MD101 : DINT;
    FAULT_CODE      AT %MD102 : DINT;

    (* ---------- state machine ---------- *)
    (* 0 = FAULTED, 1 = READY, 2 = RUNNING *)
    State           : INT := 0;
    (* 0 = idle, 1 = extending, 2 = dwelling, 3 = retracting *)
    RejStep         : INT := 0;

    (* ---------- edge detectors ---------- *)
    TrigStart       : R_TRIG;
    TrigReset       : R_TRIG;
    TrigPartAtRej   : R_TRIG;

    (* ---------- timers ---------- *)
    TmrJam          : TON;
    TmrStroke       : TON;
    TmrDwell        : TON;

    (* ---------- working flags ---------- *)
    SafetyOK        : BOOL;
    Permissive      : BOOL;
    RejectThisPart  : BOOL;
    NewFault        : DINT;
END_VAR

VAR CONSTANT
    T_JAM           : TIME := T#3000ms;
    T_STROKE        : TIME := T#500ms;
    T_DWELL         : TIME := T#200ms;

    F_NONE          : DINT := 0;
    F_ESTOP         : DINT := 10;
    F_MOTOR         : DINT := 20;
    F_AIR           : DINT := 30;
    F_JAM           : DINT := 40;
    F_NO_EXTEND     : DINT := 50;
    F_NO_RETRACT    : DINT := 60;
    F_NOT_HOME      : DINT := 70;
    F_SENSOR_CONFLICT : DINT := 80;

    ST_FAULTED      : INT := 0;
    ST_READY        : INT := 1;
    ST_RUNNING      : INT := 2;

    RJ_IDLE         : INT := 0;
    RJ_EXTEND       : INT := 1;
    RJ_DWELL        : INT := 2;
    RJ_RETRACT      : INT := 3;
END_VAR

(* =====================================================================
   1. Edge detection. Done first so every branch below sees the same
      edges within one scan.
   ===================================================================== *)
TrigStart(CLK := IN_StartPB);
TrigReset(CLK := IN_ResetPB);
TrigPartAtRej(CLK := IN_PE_Reject);

(* =====================================================================
   2. Fault scan. Highest severity wins, and a fault already standing is
      never overwritten by a lesser one - the first cause is the one the
      maintainer needs to see, not the cascade behind it.
   ===================================================================== *)
NewFault := F_NONE;

IF NOT IN_EStopOK THEN
    NewFault := F_ESTOP;
ELSIF NOT IN_MotorOK THEN
    NewFault := F_MOTOR;
ELSIF NOT IN_AirOK THEN
    NewFault := F_AIR;
ELSIF IN_CylExtended AND IN_CylRetracted THEN
    (* Physically impossible: the rod cannot be at both ends. One reed switch
       has failed on. Without this check a welded extended switch walks the
       whole reject sequence through with the rod never moving, and increments
       CNT_Reject for a part that was never pushed off. *)
    NewFault := F_SENSOR_CONFLICT;
END_IF;

(* Jam: continuous blockage at the inspection eye while running. The timer
   is held reset unless we are running, so a part sitting on a stopped belt
   is not a jam. *)
TmrJam(IN := (IN_PE_Inspect AND (State = ST_RUNNING)), PT := T_JAM);
IF TmrJam.Q AND (NewFault = F_NONE) THEN
    NewFault := F_JAM;
END_IF;

(* Cylinder off home while the belt is asked to run. Allowed during an
   active reject stroke, which is the only legitimate time it is out. *)
IF (State = ST_RUNNING) AND (RejStep = RJ_IDLE)
   AND NOT IN_CylRetracted AND (NewFault = F_NONE) THEN
    NewFault := F_NOT_HOME;
END_IF;

IF (NewFault <> F_NONE) AND (FAULT_CODE = F_NONE) THEN
    FAULT_CODE := NewFault;
END_IF;

(* Stop is deliberately NOT part of SafetyOK. A stop button is a control input,
   not a fault: folding it in here makes every normal stop raise a fault, which
   trains operators to hit reset without reading it. *)
SafetyOK := IN_EStopOK AND IN_MotorOK AND IN_AirOK;

(* =====================================================================
   3. State machine.
   ===================================================================== *)
IF FAULT_CODE <> F_NONE THEN
    State := ST_FAULTED;
END_IF;

CASE State OF

    0: (* FAULTED *)
        (* Reset only clears the fault if the cause has actually gone away.
           Pressing reset with the E-stop still latched does nothing, which
           is what stops reset becoming a second start button. *)
        (* "Cylinder home" means the home switch made AND the extended switch
           not also claiming to be made. Checking IN_CylRetracted alone lets a
           welded extended switch satisfy the reset condition, so the fault
           clears for one scan before the fault scan re-raises it. *)
        IF TrigReset.Q AND SafetyOK
           AND IN_CylRetracted AND NOT IN_CylExtended THEN
            FAULT_CODE := F_NONE;
            RejStep    := RJ_IDLE;
            State      := ST_READY;
        END_IF;

    1: (* READY *)
        IF NOT SafetyOK THEN
            State := ST_FAULTED;
        ELSIF TrigStart.Q THEN
            (* rising edge only: a tied-down start button cannot restart us *)
            State := ST_RUNNING;
        END_IF;

    2: (* RUNNING *)
        IF NOT SafetyOK THEN
            State := ST_FAULTED;
        ELSIF NOT IN_StopPB THEN
            State := ST_READY;
        END_IF;

END_CASE;

(* =====================================================================
   4. Part counting and verdict latch.
      CNT_Total counts arrivals; the verdict is latched on arrival so a
      vision head that drops its output mid-stroke cannot abort a reject
      that is already under way.
   ===================================================================== *)
IF TrigPartAtRej.Q AND (State = ST_RUNNING) THEN
    CNT_Total := CNT_Total + 1;
    IF IN_RejectFlag THEN
        RejectThisPart := TRUE;
    END_IF;
END_IF;

(* =====================================================================
   5. Reject stroke.
   ===================================================================== *)
IF State <> ST_RUNNING THEN
    (* Any stop drops the solenoid. Spring return brings it home. *)
    OUT_RejectSol  := FALSE;
    RejStep        := RJ_IDLE;
    RejectThisPart := FALSE;
    TmrStroke(IN := FALSE, PT := T_STROKE);
    TmrDwell(IN := FALSE, PT := T_DWELL);
ELSE
    CASE RejStep OF

        0: (* IDLE *)
            OUT_RejectSol := FALSE;
            TmrStroke(IN := FALSE, PT := T_STROKE);
            TmrDwell(IN := FALSE, PT := T_DWELL);
            IF RejectThisPart THEN
                RejStep := RJ_EXTEND;
            END_IF;

        1: (* EXTENDING *)
            OUT_RejectSol := TRUE;
            TmrStroke(IN := TRUE, PT := T_STROKE);
            IF IN_CylExtended THEN
                TmrStroke(IN := FALSE, PT := T_STROKE);
                RejStep := RJ_DWELL;
            ELSIF TmrStroke.Q THEN
                IF FAULT_CODE = F_NONE THEN
                    FAULT_CODE := F_NO_EXTEND;
                END_IF;
            END_IF;

        2: (* DWELL *)
            OUT_RejectSol := TRUE;
            TmrDwell(IN := TRUE, PT := T_DWELL);
            IF TmrDwell.Q THEN
                TmrDwell(IN := FALSE, PT := T_DWELL);
                RejStep := RJ_RETRACT;
            END_IF;

        3: (* RETRACTING *)
            OUT_RejectSol := FALSE;
            TmrStroke(IN := TRUE, PT := T_STROKE);
            IF IN_CylRetracted THEN
                TmrStroke(IN := FALSE, PT := T_STROKE);
                (* counted on completion of the stroke, not on the verdict *)
                CNT_Reject     := CNT_Reject + 1;
                RejectThisPart := FALSE;
                RejStep        := RJ_IDLE;
            ELSIF TmrStroke.Q THEN
                IF FAULT_CODE = F_NONE THEN
                    FAULT_CODE := F_NO_RETRACT;
                END_IF;
            END_IF;

    END_CASE;
END_IF;

(* =====================================================================
   6. Outputs. Permissives are re-evaluated every scan, so the conveyor
      drops the instant any of them goes away rather than at the next
      state transition.
   ===================================================================== *)
Permissive := SafetyOK
              AND IN_StopPB
              AND (FAULT_CODE = F_NONE)
              AND (IN_CylRetracted OR (RejStep <> RJ_IDLE));

OUT_ConveyorRun := (State = ST_RUNNING) AND Permissive;

OUT_LampRun     := (State = ST_RUNNING);
OUT_LampFault   := (State = ST_FAULTED);
OUT_LampReady   := (State = ST_READY);

END_PROGRAM


CONFIGURATION Config0
    RESOURCE Res0 ON PLC
        TASK Scan(INTERVAL := T#20ms, PRIORITY := 0);
        PROGRAM Inst0 WITH Scan : conveyor_reject;
    END_RESOURCE
END_CONFIGURATION
