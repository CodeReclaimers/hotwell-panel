"""§12.6(a): the annunciator/SOE sequence a player sees during the casualty.

Two plants, two tests:

* `test_handoff_sequence_under_two_state` is a **specification** test. It pins
  hotwell's own casualty table (its HANDOFF.md, "Achieved casualty timings vs
  targets", 0.5.0) to 0.1 s and is the regression gate on `events.py`: those
  alarm edges exist only because the panel diffs observations, since the core
  emits no FiredAction for alarm-only conditions.
* `test_panel_default_fidelity_cascade` does the same for the panel's default
  plant, Åström-Bell drum with three-element feedwater. Since hotwell 0.4.0 the
  level transmitters read the collapsed level, which falls when feed is lost, so
  the high-level alarms this casualty used to raise on that drum are gone.
"""
from __future__ import annotations

import pytest

from hotwell_panel.session import RUNNING, SimSession

CP1_TRIP_T = 300.0
TWO_STATE = {"drum_model": "two_state", "three_element": False}
PANEL_DEFAULT = {"drum_model": "astrom_bell", "three_element": True}


def run_casualty(fidelity, max_tick=40000):
    """Play the unrecovered casualty with no operator action; collect events."""
    s = SimSession()
    s.load("builtin:cp1_trip_unrecovered", fidelity)
    s.run()
    seq = []
    while s.state == RUNNING and s.sim.t < max_tick * 0.05:
        _, events, _ = s.tick()
        for e in events:
            seq.append((round(e.t - CP1_TRIP_T, 2), e.kind, e.id, e.state,
                        e.first_out))
    return s, seq


def firsts(seq, kind, state=None):
    """First occurrence time of each (id) for a kind, in order of occurrence."""
    out = {}
    for dt, k, i, st, _ in seq:
        if k == kind and (state is None or st == state) and i not in out:
            out[i] = dt
    return out


# ------------------------------------------------- specification: two_state


def test_handoff_sequence_under_two_state():
    """Reproduces the core HANDOFF casualty table (±0.1 s).

    Regenerate the reference in the core repo with
    ``python scripts/run_scenario.py cp1_trip_unrecovered --events --fidelity two_state_1e``.
    """
    s, seq = run_casualty(TWO_STATE)
    alarms = firsts(seq, "alarm", "active")
    trips = firsts(seq, "first_out")

    # hotwell 0.5.0, seconds after the CP-1 trip.
    expected = {
        "DRUM_P_HI": 19.30,     # pegging-steam demand lost, transient
        "DA_LO": 23.15,         # DA draining
        "FP1_SUCTION": 92.95,   # NPSH margin < 0.5 m sustained 5 s
        "HOTWELL_HI": 94.60,    # condensate backing up, spill valve wide open
        "FP2_SUCTION": 97.15,
        "SAFETY_VALVE": 97.55,  # feed lost at full steam draw
        "DRUM_LVL_LO": 112.20,
        "DRUM_LVL_LOLO": 127.15,  # -> MFT + turbine trip -> bus dead
    }
    print("\n  event            handoff   observed    delta")
    for aid, want in expected.items():
        got = alarms.get(aid)
        assert got is not None, f"{aid} never annunciated"
        print(f"  {aid:<16} {want:+7.1f}  {got:+8.2f}  {got - want:+7.2f}")
        assert got == pytest.approx(want, abs=0.1), aid

    # First-out order, and the initiator flag on the right entry.
    order = list(trips)
    assert order[:5] == ["CP1_TRIP:overload", "FP1_SUCTION", "FP1_TRIP:FP1_SUCTION",
                         "FP2_SUCTION", "DRUM_LVL_LOLO"], order
    initiating = [i for _, k, i, _, fo in seq if k == "first_out" and fo]
    assert initiating == ["CP1_TRIP:overload"], initiating

    # The window for the first protective trip (HANDOFF target 45-120 s).
    assert 45.0 <= trips["FP1_SUCTION"] <= 120.0
    assert s.sim.disc.plant_dead is True
    print(f"  first-out (initiating): {initiating[0]}")
    print(f"  plant dead at {s.sim.t - CP1_TRIP_T:+.2f} s rel CP-1 trip")


def test_alarm_clears_are_emitted_too():
    """A clear is a *disappearance* from `alarm_states()`, not an event.

    DRUM_P_HI is transient in this casualty — it clears around +40 s. If the
    synthesizer missed clears, that window would stay lit forever.
    """
    _, seq = run_casualty(TWO_STATE)
    clears = [(dt, i) for dt, k, i, st, _ in seq if k == "alarm" and st == "clear"]
    assert any(i == "DRUM_P_HI" for _, i in clears), clears
    first_clear = next(dt for dt, i in clears if i == "DRUM_P_HI")
    print(f"\n  DRUM_P_HI clears at {first_clear:+.2f} s rel CP-1 trip")
    assert 35.0 < first_clear < 50.0


# ------------------------------------------ specification: the panel's default


def test_panel_default_fidelity_cascade():
    """AB + 3E, against the same hotwell table."""
    s, seq = run_casualty(PANEL_DEFAULT)
    alarms = firsts(seq, "alarm", "active")
    trips = firsts(seq, "first_out")
    expected = {
        "DA_LO": 22.05, "FP1_SUCTION": 79.40, "DRUM_P_HI": 91.35, "HOTWELL_HI": 94.60,
        "SAFETY_VALVE": 99.85, "DRUM_LVL_LO": 106.55, "DRUM_LVL_LOLO": 117.80,
    }
    print("\n  AB + 3E          handoff   observed")
    for aid, want in expected.items():
        print(f"  {aid:<16} {want:+7.2f}  {alarms.get(aid, float('nan')):+8.2f}")
        assert alarms[aid] == pytest.approx(want, abs=0.1), aid
    assert not {"DRUM_LVL_HI", "DRUM_LVL_HIHI"} & alarms.keys(), \
        "the transmitters read the collapsed level: no high-level alarm here"

    initiating = [i for _, k, i, _, fo in seq if k == "first_out" and fo]
    assert initiating == ["CP1_TRIP:overload"], initiating
    assert 45.0 <= trips["FP1_SUCTION"] <= 120.0
    assert s.sim.disc.plant_dead is True
    print(f"    plant dead at {s.sim.t - CP1_TRIP_T:+.2f}")


def test_recovered_casualty_has_no_trips_under_either_fidelity():
    """§12.6(b): starting the standby CP in time saves the plant."""
    for fidelity, tag in ((TWO_STATE, "two_state+1E"),
                          (PANEL_DEFAULT, "AB+3E")):
        s = SimSession()
        s.load("builtin:cp1_trip_recovered", fidelity)
        s.run()
        seq = []
        while s.state == RUNNING:
            _, events, _ = s.tick()
            seq += events
        trips = [e.id for e in seq if e.kind == "first_out"]
        alarms = [e.id for e in seq if e.kind == "alarm" and e.state == "active"]
        print(f"\n  {tag}: first_out={trips} alarms={sorted(set(alarms))}")
        assert trips == ["CP1_TRIP:overload"], trips
        assert s.sim.disc.plant_dead is False
        assert s.sim.disc.pump_modes["cp2"] == "running"


# ------------------------------ §12.6(d): shrink/swell on recorder 1 ---------


def test_swell_shows_on_the_recorder_when_the_transmitters_read_froth():
    """The data behind the visual check in §12.6(d).

    A step increase in steam demand flashes steam in the drum, and the froth
    RISES although more water is leaving than coming in. Since hotwell 0.4.0 the
    transmitters read the water alone by default, which hides it; the plant
    setting `level_reads: froth` brings it back. Queried from the historian the
    way recorder 1 does it.
    """
    import numpy as np

    rise = {}
    print("\n  level change after the load step [mm]   +3 s    peak   +119 s")
    for reads in ("froth", "collapsed"):
        s = SimSession()
        s.load("builtin:load_step", {**PANEL_DEFAULT, "level_reads": reads})
        s.set_speed(60)
        s.run()
        while s.sim.t < 420.0:
            s.tick()
        t, series = s.sim.historian.query(["drum_level", "steam_flow"], 280.0, 420.0, 5000)
        level = 1e3 * (series["drum_level"] - np.interp(299.0, t, series["drum_level"]))
        assert np.interp(303.0, t, series["steam_flow"]) > series["steam_flow"][0] + 1.0
        rise[reads] = (np.interp(303.0, t, level), level.max(), level[-1])
        print(f"  {reads:<38}" + "".join(f"{v:+7.1f}" for v in rise[reads]))
    assert rise["froth"][0] > 10.0, "a visible swell within 3 s"
    assert rise["froth"][0] > 3.0 * rise["collapsed"][0]
    assert rise["froth"][2] < rise["froth"][1], "and it subsides"
