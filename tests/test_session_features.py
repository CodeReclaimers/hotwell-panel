"""What 0.5.0 added to a session: validated injection, procedures, end of a run at
the model's envelope."""
from __future__ import annotations

import pytest
from hotwell.faults import OPTIONAL_FAULTS
from hotwell.scenario import EVENT_TYPES

from hotwell_panel import injection
from hotwell_panel.replay import verify_session
from hotwell_panel.session import ENDED, RUNNING, SimSession

SOLAR = {"solar": True, "battery": True}


def running(tmp_path, plant=None) -> SimSession:
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:load_step", plant)
    s.run()
    return s


# ----------------------------------------------------------------- injection


def test_every_hotwell_event_has_a_form(tmp_path):
    """A fault type added to hotwell fails here until the instructor gets it."""
    forms = {f["event"] for f in injection.describe(running(tmp_path, SOLAR).sim)}
    assert forms == set(EVENT_TYPES) - {"action"}
    base = {f["event"] for f in injection.describe(running(tmp_path).sim)}
    print(f"\n  {len(forms)} events with everything fitted, {len(base)} without")
    assert base == forms - set(OPTIONAL_FAULTS)


def test_every_form_works_as_offered(tmp_path):
    """Each event, with each of its choices, at the form's defaults: accepted and
    survived for a second of plant time."""
    s = running(tmp_path, SOLAR)
    n = 0
    for form in injection.describe(s.sim):
        choice = next((p for p in form["params"] if p["name"] == "kind"), None) or next(
            (p for p in form["params"] if p["kind"] == "choice"), None)
        for value in choice["choices"] if choice else [None]:
            params = {p["name"]: p["default"] for p in form["params"]}
            if choice:
                params[choice["name"]] = value
            params = {p["name"]: params[p["name"]] for p in form["params"]
                      if all(params[k] == v for k, v in (p.get("when") or {}).items())}
            t = running(tmp_path, SOLAR)
            t.inject_event(form["event"], params)
            t.set_speed(20)
            t.tick()
            assert t.log.records[0].kind == form["event"]
            assert t.state == RUNNING, (form["event"], params)
            n += 1
    print(f"\n  {n} event forms inserted")


@pytest.mark.parametrize("etype,params,why", [
    ("action", {"command": {"cp1.stop": True}}, "not an event"),
    ("explode", {}, "not an event"),
    ("trip_pump", {"target": "cp9"}, "no pump"),
    ("trip_battery", {}, "no battery"),
    ("cloud", {"depth": 0.5, "ramp_s": 1, "duration_s": 5}, "no solar"),
    ("tube_leak", {"m_dot_design": -1}, "must be >= 0"),
    ("pump_degrade", {"target": "cp1"}, "missing"),
    ("sensor_fault", {"target": "sunlight", "kind": "bias", "bias": 1}, "no instrument"),
    ("sensor_fault", {"target": "drum_level", "kind": "melt"}, "kind"),
    ("set_load", {"target": "everything"}, "no load block"),
    ("set_load", {"delta_mw": "lots"}, "could not convert"),
    ("set_load", {"delta_mw": float("nan")}, "finite"),
])
def test_bad_events_are_refused_before_they_reach_the_plant(tmp_path, etype, params, why):
    s = running(tmp_path)
    with pytest.raises(injection.InjectionError, match=why) as exc:
        s.inject_event(etype, params)
    print(f"\n  {etype} {params} -> {exc.value}")
    s.tick()
    assert s.log.records == [] and s.state == RUNNING


def test_timed_sensor_fault_clears(tmp_path):
    s = running(tmp_path)
    s.inject_event("sensor_fault", {"target": "da_level", "kind": "bias", "bias": 0.3,
                                    "duration_s": 5.0})
    seen = []
    for _ in range(140):
        s.tick()
        seen.append(s.sim.last_obs.values["da_level"])
    # The level loop answers the false reading meanwhile, so look at the two jumps.
    drop = seen[95] - seen[105]
    print(f"\n  first reading {seen[0]:+.2f} m; at 5 s it drops by {drop:.2f} m")
    assert seen[0] == pytest.approx(0.3, abs=0.02)
    assert drop == pytest.approx(0.3, abs=0.03)


# ---------------------------------------------------------------- procedures


def test_background_operator_swaps_the_pumps(tmp_path):
    s = running(tmp_path)
    s.start_procedure("NOP-01", {"from": "cp1", "to": "cp2"})
    s.set_speed(20)
    steps = []
    while s.sim.t < 280.0:
        steps += [e.text for e in s.tick()[1] if e.kind == "procedure"]
        if s.sim.t == 21.0:
            assert s.status()["procedure"]["id"] == "NOP-01"
    print("\n  " + "\n  ".join(steps))
    assert "COMPLETED" in steps[-1]
    modes = s.sim.disc.pump_modes
    assert (modes["cp1"], modes["cp2"]) == ("stopped", "running")
    assert {r.source for r in s.log.records} == {"procedure"}
    assert s.status()["procedure"] is None


def test_taking_over_stops_the_operator(tmp_path):
    s = running(tmp_path)
    s.start_procedure("NOP-01", {})
    for _ in range(40):
        s.tick()
    assert s.stop_procedure()[0].state == "stopped"
    for _ in range(400):
        s.tick()
    assert s.log.records == [], "CP-2 must not start after the takeover"


@pytest.mark.parametrize("proc_id,params,why", [
    ("NOP-05", {}, "no procedure"), ("NOP-01", {"to": "cp1"}, "two different"),
    ("NOP-01", {"to": "cp7"}, "no such pump"), ("NOP-01", {"pump": "cp1"}, "unknown parameter"),
])
def test_bad_procedure_requests_are_refused(tmp_path, proc_id, params, why):
    s = running(tmp_path)
    with pytest.raises(ValueError, match=why):
        s.start_procedure(proc_id, params)
    assert s.status()["procedure"] is None


# ------------------------------------------------------------- envelope exit


def test_leaving_the_model_ends_the_run_and_replays(tmp_path):
    """Past its physical envelope the core stops at the last valid state and
    refuses to go on; the session must end there, not crash."""
    s = running(tmp_path)
    for _ in range(20):
        s.tick()
    s.sim.plant.envelope = lambda y, aux: "test: outside the envelope"
    s.set_speed(20)
    frame, events, _ = s.tick()
    print(f"\n  {[e.text for e in events]}")
    assert s.state == ENDED and frame.status["end_reason"] == "envelope_exit"
    assert [e.kind for e in events] == ["envelope_exit"]
    assert s.tick() == (None, [], [])
    with pytest.raises(RuntimeError, match="has ended"):
        s.inject_event("trip_pump", {"target": "cp1"})
    r = verify_session(s.export(stamp="env"), tmp_path / "env.yaml")
    assert r["match"] and r["actual_end_tick"] == 20
