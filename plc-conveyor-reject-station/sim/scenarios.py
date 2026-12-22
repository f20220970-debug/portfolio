"""Field-device models and the fault-injection scenarios.

softplc.py is the program. This file is the plant it talks to: a cylinder that
takes real time to move and can be made to stick, a photo-eye shadow that can be
made to persist, and the scenario runners that drive both.

Every scenario returns a DowntimeEvent list as well as the scan log, so the same
run feeds both the interlock tests and the OEE/Pareto analysis.
"""

from __future__ import annotations

from dataclasses import dataclass

from softplc import (
    FAULT_NAMES,
    F_NONE,
    RJ_IDLE,
    ST_RUNNING,
    ConveyorRejectPLC,
    Inputs,
    Run,
    bring_online,
)

STROKE_TIME_MS = 160  # healthy cylinder, comfortably inside T_STROKE = 500 ms


class Cylinder:
    """Single-acting cylinder with spring return and two reed switches.

    stick_extending / stick_retracting make the cylinder refuse to move in that
    direction, which is how CYL_NO_EXTEND and CYL_NO_RETRACT get provoked
    without touching the program.
    """

    def __init__(
        self,
        stroke_ms: int = STROKE_TIME_MS,
        stick_extending: bool = False,
        stick_retracting: bool = False,
    ) -> None:
        self.stroke_ms = stroke_ms
        self.stick_extending = stick_extending
        self.stick_retracting = stick_retracting
        self.pos = 0.0  # 0.0 = home, 1.0 = fully extended

    def step(self, solenoid: bool, dt_ms: int) -> tuple[bool, bool]:
        step = dt_ms / self.stroke_ms
        if solenoid:
            if not self.stick_extending:
                self.pos = min(1.0, self.pos + step)
        else:
            if not self.stick_retracting:
                self.pos = max(0.0, self.pos - step)
        extended = self.pos >= 1.0
        retracted = self.pos <= 0.0
        return extended, retracted


@dataclass
class DowntimeEvent:
    """One stoppage, reason-coded. This is what the Pareto consumes."""

    start_ms: int
    end_ms: int | None
    code: int

    @property
    def name(self) -> str:
        return FAULT_NAMES[self.code]

    @property
    def duration_ms(self) -> int | None:
        return None if self.end_ms is None else self.end_ms - self.start_ms


def extract_downtime(run: Run) -> list[DowntimeEvent]:
    """Walk the scan log and turn fault-code transitions into events."""
    events: list[DowntimeEvent] = []
    current: DowntimeEvent | None = None
    for s in run.snapshots:
        if s.fault_code != F_NONE and current is None:
            current = DowntimeEvent(start_ms=s.t_ms, end_ms=None, code=s.fault_code)
        elif s.fault_code == F_NONE and current is not None:
            current.end_ms = s.t_ms
            events.append(current)
            current = None
    if current is not None:
        events.append(current)
    return events


class Station:
    """PLC plus the field devices that answer it."""

    def __init__(self, cylinder: Cylinder | None = None, scan_ms: int = 20) -> None:
        self.plc = ConveyorRejectPLC(scan_ms=scan_ms)
        self.cyl = cylinder or Cylinder()
        self.run = Run()
        self.base = Inputs()

    def _closed_loop(self, i: Inputs) -> Inputs:
        """Let the cylinder respond to the solenoid before the next scan."""
        ext, ret = self.cyl.step(self.plc.out.reject_sol, self.plc.scan_ms)
        return i.with_(cyl_extended=ext, cyl_retracted=ret)

    def hold(self, i: Inputs, ms: int) -> "Station":
        for _ in range(max(1, ms // self.plc.scan_ms)):
            self.run.snapshots.append(self.plc.scan(self._closed_loop(i)))
        return self

    def pulse(self, i: Inputs, ms: int = 100, **kw) -> "Station":
        self.hold(i.with_(**kw), ms)
        self.hold(i, self.plc.scan_ms * 2)
        return self

    def online(self) -> "Station":
        self.hold(self.base, 100)
        self.pulse(self.base, ms=100, reset_pb=True)
        self.pulse(self.base, ms=100, start_pb=True)
        return self

    def feed_part(self, reject: bool, gap_ms: int = 700) -> "Station":
        """One part past the inspection eye, then the reject eye."""
        self.pulse(self.base, ms=120, pe_inspect=True)
        self.pulse(self.base, ms=80, pe_reject=True, reject_flag=reject)
        self.hold(self.base, gap_ms)
        return self

    @property
    def last(self):
        return self.run.last

    @property
    def downtime(self) -> list[DowntimeEvent]:
        return extract_downtime(self.run)

    @property
    def running_ms(self) -> int:
        return sum(
            self.plc.scan_ms
            for s in self.run.snapshots
            if s.state == ST_RUNNING and s.fault_code == F_NONE
        )


# ------------------------------------------------------------- scenarios


def scenario_clean_run(parts: int = 30, reject_every: int = 6) -> Station:
    """A shift with no faults. The baseline every other scenario is read against."""
    st = Station().online()
    for n in range(1, parts + 1):
        st.feed_part(reject=(n % reject_every == 0))
    return st


def scenario_jam() -> Station:
    """Inspection eye blocked past T_JAM, then cleared and reset."""
    st = Station().online()
    st.feed_part(reject=False)
    st.hold(st.base.with_(pe_inspect=True), 3600)  # blocked past T_JAM
    st.hold(st.base, 400)  # operator clears the jam
    st.pulse(st.base, ms=100, reset_pb=True)
    st.pulse(st.base, ms=100, start_pb=True)
    st.feed_part(reject=False)
    return st


def scenario_cylinder_sticks_extending() -> Station:
    st = Station(cylinder=Cylinder(stick_extending=True)).online()
    st.feed_part(reject=True)
    st.hold(st.base, 800)
    return st


def scenario_cylinder_sticks_retracting() -> Station:
    st = Station(cylinder=Cylinder(stick_retracting=True)).online()
    st.feed_part(reject=True)
    st.hold(st.base, 1200)
    return st


def scenario_estop() -> Station:
    st = Station().online()
    st.feed_part(reject=False)
    st.hold(st.base.with_(estop_ok=False), 600)
    st.hold(st.base, 400)
    st.pulse(st.base, ms=100, reset_pb=True)
    st.pulse(st.base, ms=100, start_pb=True)
    return st


def scenario_air_loss() -> Station:
    st = Station().online()
    st.feed_part(reject=False)
    st.hold(st.base.with_(air_ok=False), 1000)
    st.hold(st.base, 200)
    st.pulse(st.base, ms=100, reset_pb=True)
    st.pulse(st.base, ms=100, start_pb=True)
    return st


def scenario_motor_fault() -> Station:
    st = Station().online()
    st.feed_part(reject=False)
    st.hold(st.base.with_(motor_ok=False), 1400)
    st.hold(st.base, 200)
    st.pulse(st.base, ms=100, reset_pb=True)
    st.pulse(st.base, ms=100, start_pb=True)
    return st


ALL_SCENARIOS = {
    "clean_run": scenario_clean_run,
    "jam": scenario_jam,
    "cyl_no_extend": scenario_cylinder_sticks_extending,
    "cyl_no_retract": scenario_cylinder_sticks_retracting,
    "estop": scenario_estop,
    "air_loss": scenario_air_loss,
    "motor_fault": scenario_motor_fault,
}
