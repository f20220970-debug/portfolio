"""Interlock and sequence tests.

Each test names the failure it is guarding against, because a passing test whose
purpose nobody remembers gets deleted the first time it is inconvenient.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sim"))

from scenarios import (  # noqa: E402
    Cylinder,
    Station,
    scenario_clean_run,
    scenario_jam,
)
from softplc import (  # noqa: E402
    F_AIR,
    F_ESTOP,
    F_JAM,
    F_MOTOR,
    F_NO_EXTEND,
    F_NO_RETRACT,
    F_NONE,
    F_SENSOR_CONFLICT,
    F_NOT_HOME,
    RJ_IDLE,
    ST_FAULTED,
    ST_READY,
    ST_RUNNING,
    ConveyorRejectPLC,
    Inputs,
    Run,
)


# ------------------------------------------------------------ power-up


def test_powers_up_faulted_not_running():
    """A PLC that comes up running is a PLC that starts a line on a power dip."""
    st = Station()
    st.hold(st.base, 200)
    assert st.last.state == ST_FAULTED
    assert st.last.outputs.conveyor_run is False


def test_reset_alone_does_not_start_the_conveyor():
    st = Station()
    st.hold(st.base, 100)
    st.pulse(st.base, ms=100, reset_pb=True)
    assert st.last.state == ST_READY
    assert st.last.outputs.conveyor_run is False


def test_reset_then_start_runs():
    st = Station().online()
    assert st.last.state == ST_RUNNING
    assert st.last.outputs.conveyor_run is True


# --------------------------------------------------------------- safety


def test_estop_drops_the_conveyor_within_one_scan():
    st = Station().online()
    before = len(st.run.snapshots)
    st.hold(st.base.with_(estop_ok=False), 20)
    first_scan_after = st.run.snapshots[before]
    assert first_scan_after.outputs.conveyor_run is False
    assert first_scan_after.fault_code == F_ESTOP


def test_reset_while_estop_still_open_does_nothing():
    """Reset must not become a second start button."""
    st = Station().online()
    st.hold(st.base.with_(estop_ok=False), 200)
    st.pulse(st.base.with_(estop_ok=False), ms=200, reset_pb=True)
    assert st.last.state == ST_FAULTED
    assert st.last.fault_code == F_ESTOP


def test_first_cause_wins_when_two_faults_arrive_together():
    """The maintainer needs the cause, not the cascade behind it."""
    st = Station().online()
    st.hold(st.base.with_(estop_ok=False, motor_ok=False, air_ok=False), 200)
    assert st.last.fault_code == F_ESTOP


def test_air_loss_faults_and_stops():
    st = Station().online()
    st.hold(st.base.with_(air_ok=False), 200)
    assert st.last.fault_code == F_AIR
    assert st.last.outputs.conveyor_run is False


def test_motor_fault_stops():
    st = Station().online()
    st.hold(st.base.with_(motor_ok=False), 200)
    assert st.last.fault_code == F_MOTOR
    assert st.last.outputs.conveyor_run is False


def test_stop_button_returns_to_ready_not_faulted():
    """Stop is not a fault. Requiring a reset after every stop trains operators
    to reach for reset reflexively, which is how a real fault gets cleared
    without being read."""
    st = Station().online()
    st.pulse(st.base, ms=100, stop_pb=False)
    assert st.last.state == ST_READY
    assert st.last.fault_code == F_NONE


# -------------------------------------------------------- anti-tie-down


def test_held_start_button_cannot_restart_after_a_stop():
    """Taped-over start button. The classic."""
    st = Station().online()
    held = st.base.with_(start_pb=True)
    st.hold(held, 200)                      # start held down while running
    st.hold(held.with_(stop_pb=False), 200)  # operator stops the line
    st.hold(held, 400)                      # start still held
    assert st.last.state == ST_READY
    assert st.last.outputs.conveyor_run is False


def test_held_start_button_cannot_restart_after_a_fault():
    st = Station().online()
    held = st.base.with_(start_pb=True)
    st.hold(held.with_(estop_ok=False), 200)
    st.hold(held, 200)                       # E-stop released, start still held
    st.pulse(held, ms=100, reset_pb=True)    # fault cleared
    assert st.last.state == ST_READY
    assert st.last.outputs.conveyor_run is False


# ------------------------------------------------------------------ jam


def test_short_blockage_is_not_a_jam():
    """A long part or a slow belt must not fault the line."""
    st = Station().online()
    st.hold(st.base.with_(pe_inspect=True), 2000)  # under T_JAM = 3000 ms
    st.hold(st.base, 100)
    assert st.last.fault_code == F_NONE
    assert st.last.state == ST_RUNNING


def test_continuous_blockage_past_the_timer_is_a_jam():
    st = Station().online()
    st.hold(st.base.with_(pe_inspect=True), 3200)
    assert st.last.fault_code == F_JAM
    assert st.last.outputs.conveyor_run is False


def test_jam_timer_does_not_accumulate_across_separate_parts():
    """Ten normal parts in a row must not add up to a jam."""
    st = Station().online()
    for _ in range(10):
        st.hold(st.base.with_(pe_inspect=True), 1000)
        st.hold(st.base, 200)
    assert st.last.fault_code == F_NONE


def test_jam_clears_to_ready_and_needs_a_deliberate_start():
    st = scenario_jam()
    codes = [e.code for e in st.downtime]
    assert F_JAM in codes
    assert st.last.state == ST_RUNNING  # only because the scenario presses start


# ------------------------------------------------- the reject sequence


def test_good_part_counts_but_does_not_fire_the_cylinder():
    st = Station().online()
    st.feed_part(reject=False)
    assert st.last.cnt_total == 1
    assert st.last.cnt_reject == 0
    assert st.last.outputs.reject_sol is False


def test_bad_part_completes_a_full_stroke_and_counts_once():
    st = Station().online()
    st.feed_part(reject=True)
    assert st.last.cnt_total == 1
    assert st.last.cnt_reject == 1
    assert st.last.rej_step == RJ_IDLE
    assert st.last.outputs.reject_sol is False


def test_verdict_is_latched_so_a_dropped_flag_cannot_abort_the_stroke():
    """The vision head drops its output the instant the part moves on. If the
    program read the live flag the cylinder would stop half out."""
    st = Station().online()
    st.pulse(st.base, ms=80, pe_reject=True, reject_flag=True)
    st.hold(st.base, 600)  # flag long gone, stroke must still complete
    assert st.last.cnt_reject == 1
    assert st.last.fault_code == F_NONE


def test_cylinder_that_will_not_extend_raises_no_extend():
    st = Station(cylinder=Cylinder(stick_extending=True)).online()
    st.feed_part(reject=True)
    st.hold(st.base, 800)
    assert st.last.fault_code == F_NO_EXTEND
    assert st.last.outputs.conveyor_run is False


def test_cylinder_that_will_not_come_home_raises_no_retract():
    st = Station(cylinder=Cylinder(stick_retracting=True)).online()
    st.feed_part(reject=True)
    st.hold(st.base, 1200)
    assert st.last.fault_code == F_NO_RETRACT


def test_cylinder_off_home_while_idle_stops_the_belt():
    """A cylinder stuck half out while the belt runs is the one that wrecks
    product and guarding, so it is a permissive, not just a sequence step."""
    plc = ConveyorRejectPLC()
    run = Run()
    base = Inputs()
    run.hold(plc, base, 100)
    run.pulse(plc, base, ms=100, reset_pb=True)
    run.pulse(plc, base, ms=100, start_pb=True)
    assert run.last.state == ST_RUNNING
    run.hold(plc, base.with_(cyl_retracted=False), 100)
    assert run.last.fault_code == F_NOT_HOME
    assert run.last.outputs.conveyor_run is False


def test_both_cylinder_sensors_made_at_once_is_a_fault():
    """A welded extended reed switch. The rod never leaves home, but EXTEND
    sees its confirmation, DWELL times out, RETRACT sees home, and the stroke
    "completes" — incrementing CNT_Reject for a part that was never pushed off.
    Both sensors made is physically impossible, so it is caught as a sensor
    fault before the sequence can start."""

    class StuckExtended(Cylinder):
        def step(self, solenoid, dt_ms):
            return True, True

    st = Station(cylinder=StuckExtended()).online()
    st.feed_part(reject=True)
    assert st.last.fault_code == F_SENSOR_CONFLICT
    assert st.last.cnt_reject == 0
    assert st.last.outputs.conveyor_run is False


def test_sensor_conflict_cannot_be_reset_away():
    """Reset clears a fault only when the cause has gone. A failed reed switch
    has not gone anywhere, so the line stays down until someone fixes it."""

    class StuckExtended(Cylinder):
        def step(self, solenoid, dt_ms):
            return True, True

    st = Station(cylinder=StuckExtended()).online()
    st.hold(st.base, 100)
    mark = len(st.run.snapshots)
    st.pulse(st.base, ms=200, reset_pb=True)

    # Not just "faulted afterwards" — never cleared at all. Checking only the
    # final state hides a one-scan blip where the fault clears and the machine
    # sits in READY until the next fault scan re-raises it.
    for s in st.run.snapshots[mark:]:
        assert s.fault_code == F_SENSOR_CONFLICT
        assert s.state == ST_FAULTED


def test_stop_mid_stroke_drops_the_solenoid():
    st = Station(cylinder=Cylinder(stroke_ms=400)).online()
    st.pulse(st.base, ms=40, pe_reject=True, reject_flag=True)
    st.hold(st.base, 100)                      # mid-extend
    assert st.last.outputs.reject_sol is True
    st.hold(st.base.with_(stop_pb=False), 60)
    assert st.last.outputs.reject_sol is False


# ------------------------------------------------------------ counting


def test_counts_match_the_feed_over_a_clean_run():
    st = scenario_clean_run(parts=30, reject_every=6)
    assert st.last.cnt_total == 30
    assert st.last.cnt_reject == 5
    assert st.last.fault_code == F_NONE
    assert [e.code for e in st.downtime] == []


def test_reject_counts_on_completed_stroke_not_on_verdict():
    """If the stroke faults half way, the part was never pushed off, so it must
    not appear in the reject count."""
    st = Station(cylinder=Cylinder(stick_extending=True)).online()
    st.feed_part(reject=True)
    st.hold(st.base, 800)
    assert st.last.cnt_total == 1
    assert st.last.cnt_reject == 0


@pytest.mark.parametrize("scan_ms", [10, 20, 50])
def test_behaviour_is_stable_across_scan_times(scan_ms):
    """Logic that only works at one scan rate is logic that breaks when someone
    adds a rung."""
    st = Station(scan_ms=scan_ms).online()
    st.feed_part(reject=True)
    assert st.last.cnt_reject == 1
    assert st.last.fault_code == F_NONE
