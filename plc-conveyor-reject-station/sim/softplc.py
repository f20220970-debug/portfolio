"""A scan-cycle model of st/conveyor_reject.st.

This is not a PLC emulator. It is a faithful re-implementation of one program,
written so the interlocks can be tested without hardware and so a fault can be
injected on demand and logged. The structure deliberately mirrors the ST file
section by section; if you change one, change the other and the tests will tell
you whether they still agree.

Timers follow IEC 61131-3 TON semantics: Q goes true once IN has been
continuously true for PT, and the elapsed time resets the moment IN goes false.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

# ---------------------------------------------------------------- constants

T_JAM_MS = 3000
T_STROKE_MS = 500
T_DWELL_MS = 200

F_NONE = 0
F_ESTOP = 10
F_MOTOR = 20
F_AIR = 30
F_JAM = 40
F_NO_EXTEND = 50
F_NO_RETRACT = 60
F_NOT_HOME = 70
F_SENSOR_CONFLICT = 80

FAULT_NAMES = {
    F_NONE: "NONE",
    F_ESTOP: "ESTOP",
    F_MOTOR: "MOTOR_FAULT",
    F_AIR: "AIR_LOW",
    F_JAM: "JAM_INSPECT",
    F_NO_EXTEND: "CYL_NO_EXTEND",
    F_NO_RETRACT: "CYL_NO_RETRACT",
    F_NOT_HOME: "CYL_NOT_HOME",
    F_SENSOR_CONFLICT: "CYL_SENSOR_CONFLICT",
}

ST_FAULTED, ST_READY, ST_RUNNING = 0, 1, 2
STATE_NAMES = {ST_FAULTED: "FAULTED", ST_READY: "READY", ST_RUNNING: "RUNNING"}

RJ_IDLE, RJ_EXTEND, RJ_DWELL, RJ_RETRACT = 0, 1, 2, 3


# ------------------------------------------------------- function blocks


class TON:
    """IEC 61131-3 on-delay timer."""

    def __init__(self, preset_ms: int) -> None:
        self.preset_ms = preset_ms
        self.elapsed_ms = 0
        self.q = False

    def __call__(self, enable: bool, dt_ms: int) -> bool:
        if enable:
            if self.elapsed_ms < self.preset_ms:
                self.elapsed_ms += dt_ms
            self.q = self.elapsed_ms >= self.preset_ms
        else:
            self.elapsed_ms = 0
            self.q = False
        return self.q


class RTrig:
    """IEC 61131-3 rising-edge detector."""

    def __init__(self) -> None:
        self._prev = False
        self.q = False

    def __call__(self, clk: bool) -> bool:
        self.q = clk and not self._prev
        self._prev = clk
        return self.q


# ------------------------------------------------------------------- I/O


@dataclass(frozen=True)
class Inputs:
    """Field inputs. The NC devices default to their healthy state, which is 1.

    start_pb, pe_inspect, pe_reject and reject_flag are normally open and so
    default to 0. stop_pb, estop_ok, air_ok, motor_ok are normally closed: a
    cut wire reads False, which is the same thing the program does with a
    genuinely pressed stop or a genuinely open E-stop string.
    """

    start_pb: bool = False
    stop_pb: bool = True
    estop_ok: bool = True
    reset_pb: bool = False
    pe_inspect: bool = False
    pe_reject: bool = False
    reject_flag: bool = False
    air_ok: bool = True
    motor_ok: bool = True
    cyl_extended: bool = False
    cyl_retracted: bool = True

    def with_(self, **kw) -> "Inputs":
        return replace(self, **kw)


@dataclass
class Outputs:
    conveyor_run: bool = False
    reject_sol: bool = False
    lamp_run: bool = False
    lamp_fault: bool = False
    lamp_ready: bool = False


@dataclass
class Snapshot:
    """One scan's worth of observable state, for logging and assertions."""

    t_ms: int
    state: int
    rej_step: int
    fault_code: int
    cnt_total: int
    cnt_reject: int
    outputs: Outputs

    @property
    def state_name(self) -> str:
        return STATE_NAMES[self.state]

    @property
    def fault_name(self) -> str:
        return FAULT_NAMES[self.fault_code]


# -------------------------------------------------------------- the program


class ConveyorRejectPLC:
    """Mirrors PROGRAM conveyor_reject."""

    def __init__(self, scan_ms: int = 20) -> None:
        self.scan_ms = scan_ms
        self.t_ms = 0

        self.state = ST_FAULTED
        self.rej_step = RJ_IDLE
        self.fault_code = F_NONE
        self.cnt_total = 0
        self.cnt_reject = 0
        self.reject_this_part = False

        self.trig_start = RTrig()
        self.trig_reset = RTrig()
        self.trig_part = RTrig()

        self.tmr_jam = TON(T_JAM_MS)
        self.tmr_stroke = TON(T_STROKE_MS)
        self.tmr_dwell = TON(T_DWELL_MS)

        self.out = Outputs()

    # -- section 1 .. 6 below follow the ST file's numbered sections ------

    def scan(self, i: Inputs) -> Snapshot:
        dt = self.scan_ms
        self.t_ms += dt

        # 1. edge detection
        start_edge = self.trig_start(i.start_pb)
        reset_edge = self.trig_reset(i.reset_pb)
        part_edge = self.trig_part(i.pe_reject)

        # 2. fault scan, highest severity first, first cause wins
        new_fault = F_NONE
        if not i.estop_ok:
            new_fault = F_ESTOP
        elif not i.motor_ok:
            new_fault = F_MOTOR
        elif not i.air_ok:
            new_fault = F_AIR
        elif i.cyl_extended and i.cyl_retracted:
            # Physically impossible: the rod cannot be at both ends. One reed
            # switch has failed on. Without this check a welded extended switch
            # walks the whole reject sequence through with the rod never
            # moving, and increments CNT_Reject for a part that was never
            # pushed off.
            new_fault = F_SENSOR_CONFLICT

        jam = self.tmr_jam(i.pe_inspect and self.state == ST_RUNNING, dt)
        if jam and new_fault == F_NONE:
            new_fault = F_JAM

        if (
            self.state == ST_RUNNING
            and self.rej_step == RJ_IDLE
            and not i.cyl_retracted
            and new_fault == F_NONE
        ):
            new_fault = F_NOT_HOME

        if new_fault != F_NONE and self.fault_code == F_NONE:
            self.fault_code = new_fault

        # Stop is deliberately NOT part of safety_ok. A stop button is a control
        # input, not a fault: folding it in here makes every normal stop raise a
        # fault, which trains operators to hit reset without reading it.
        safety_ok = i.estop_ok and i.motor_ok and i.air_ok

        # 3. state machine
        if self.fault_code != F_NONE:
            self.state = ST_FAULTED

        if self.state == ST_FAULTED:
            # "Cylinder home" means the home switch made AND the extended
            # switch not also claiming to be made. Checking cyl_retracted alone
            # lets a welded extended switch satisfy the reset condition, so the
            # fault clears for one scan before the fault scan re-raises it.
            if (
                reset_edge
                and safety_ok
                and i.cyl_retracted
                and not i.cyl_extended
            ):
                self.fault_code = F_NONE
                self.rej_step = RJ_IDLE
                self.state = ST_READY
        elif self.state == ST_READY:
            if not safety_ok:
                self.state = ST_FAULTED
            elif start_edge:
                self.state = ST_RUNNING
        elif self.state == ST_RUNNING:
            if not safety_ok:
                self.state = ST_FAULTED
            elif not i.stop_pb:
                self.state = ST_READY

        # 4. part counting and verdict latch
        if part_edge and self.state == ST_RUNNING:
            self.cnt_total += 1
            if i.reject_flag:
                self.reject_this_part = True

        # 5. reject stroke
        if self.state != ST_RUNNING:
            self.out.reject_sol = False
            self.rej_step = RJ_IDLE
            self.reject_this_part = False
            self.tmr_stroke(False, dt)
            self.tmr_dwell(False, dt)
        else:
            if self.rej_step == RJ_IDLE:
                self.out.reject_sol = False
                self.tmr_stroke(False, dt)
                self.tmr_dwell(False, dt)
                if self.reject_this_part:
                    self.rej_step = RJ_EXTEND

            elif self.rej_step == RJ_EXTEND:
                self.out.reject_sol = True
                timed_out = self.tmr_stroke(True, dt)
                if i.cyl_extended:
                    self.tmr_stroke(False, dt)
                    self.rej_step = RJ_DWELL
                elif timed_out and self.fault_code == F_NONE:
                    self.fault_code = F_NO_EXTEND

            elif self.rej_step == RJ_DWELL:
                self.out.reject_sol = True
                if self.tmr_dwell(True, dt):
                    self.tmr_dwell(False, dt)
                    self.rej_step = RJ_RETRACT

            elif self.rej_step == RJ_RETRACT:
                self.out.reject_sol = False
                timed_out = self.tmr_stroke(True, dt)
                if i.cyl_retracted:
                    self.tmr_stroke(False, dt)
                    self.cnt_reject += 1
                    self.reject_this_part = False
                    self.rej_step = RJ_IDLE
                elif timed_out and self.fault_code == F_NONE:
                    self.fault_code = F_NO_RETRACT

        # 6. outputs
        permissive = (
            safety_ok
            and i.stop_pb
            and self.fault_code == F_NONE
            and (i.cyl_retracted or self.rej_step != RJ_IDLE)
        )
        self.out.conveyor_run = self.state == ST_RUNNING and permissive
        self.out.lamp_run = self.state == ST_RUNNING
        self.out.lamp_fault = self.state == ST_FAULTED
        self.out.lamp_ready = self.state == ST_READY

        return Snapshot(
            t_ms=self.t_ms,
            state=self.state,
            rej_step=self.rej_step,
            fault_code=self.fault_code,
            cnt_total=self.cnt_total,
            cnt_reject=self.cnt_reject,
            outputs=replace(self.out),
        )


# ------------------------------------------------------------- run helpers


@dataclass
class Run:
    """The scan-by-scan record of a simulated run."""

    snapshots: list = field(default_factory=list)

    @property
    def last(self) -> Snapshot:
        return self.snapshots[-1]

    def hold(self, plc: ConveyorRejectPLC, i: Inputs, ms: int) -> "Run":
        for _ in range(max(1, ms // plc.scan_ms)):
            self.snapshots.append(plc.scan(i))
        return self

    def pulse(
        self, plc: ConveyorRejectPLC, base: Inputs, ms: int = 100, **kw
    ) -> "Run":
        """Assert some inputs for ms, then return them to the base state."""
        self.hold(plc, base.with_(**kw), ms)
        self.hold(plc, base, plc.scan_ms * 2)
        return self


def bring_online(plc: ConveyorRejectPLC, run: Run, base: Inputs) -> Inputs:
    """Power-up lands in FAULTED. Reset, then start. Returns the base inputs."""
    run.hold(plc, base, 100)
    run.pulse(plc, base, ms=100, reset_pb=True)
    run.pulse(plc, base, ms=100, start_pb=True)
    return base
