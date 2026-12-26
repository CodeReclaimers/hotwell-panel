"""§12.2 — the flagship: a live session replays bit-identically headlessly.

Drive a scripted casualty plus recovery through `SimSession` exactly as the
WebSocket layer does (queue an action, let the tick boundary apply it), export
the session, convert it with `session_to_scenario.py`'s own code, replay
headlessly, and compare `hotwell`'s state-history hash.

This is the contract that makes phase-4 human-vs-agent comparison possible, so
the tests here also cover the two ways it can silently break: same-tick
ordering, and the exact time stamped on an event.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from hotwell.simulator import DT

from hotwell_panel.replay import verify_session
from hotwell_panel.session import ENDED, RUNNING, SimSession, tick_of
from hotwell_panel.sessionlog import LogRecord, to_scenario_dict

REPO = Path(__file__).resolve().parents[1]


def drive(session: SimSession, until_tick: int, script=None) -> None:
    """Run wall ticks, submitting scripted commands at their tick, as the
    server's real-time loop does."""
    script = dict(script or {})
    while tick_of(session.sim.t) < until_tick and session.state == RUNNING:
        for tick, submit in list(script.items()):
            if tick_of(session.sim.t) == tick:
                submit(session)
                del script[tick]
        session.tick()


# --------------------------------------------------------------- flagship


@pytest.mark.parametrize("scenario_ref,until,script_desc", [
    ("builtin:cp1_trip_unrecovered", 20000, "cascade run to termination"),
])
def test_replay_reproduces_state_history_hash(tmp_path, scenario_ref, until,
                                              script_desc):
    s = SimSession(sessions_dir=tmp_path)
    s.load(scenario_ref)
    s.run()
    # An operator action, a rejected action, and an instructor injection —
    # everything that can enter the simulator from outside.
    script = {
        200: lambda ss: ss.submit_action({"governor.load_ref_mw": 59.5}),
        400: lambda ss: ss.submit_action({"cp1.start": True}),   # running -> reject
        7000: lambda ss: ss.inject_event("set_air_ingress", {"value": 200.0}),
    }
    drive(s, until, script)
    # The run must actually terminate, so the replay covers the early-break
    # branch where both runs have to agree on WHERE they stopped.
    assert s.state == ENDED, f"expected termination, got {s.state}"

    session_path = s.export(stamp="test")
    scenario_path = tmp_path / "derived.yaml"
    r = verify_session(session_path, scenario_path)

    print(f"\n  scenario   : {scenario_ref} ({script_desc})")
    print(f"  records    : {r['n_records']}")
    print(f"  end tick   : live {r['expected_end_tick']}  "
          f"replay {r['actual_end_tick']}")
    print(f"  plant_dead : live {r['expected_plant_dead']}  "
          f"replay {r['actual_plant_dead']}")
    print(f"  hash live  : {r['expected_hash']}")
    print(f"  hash replay: {r['actual_hash']}")

    assert r["expected_hash"], "live session recorded no hash"
    assert r["actual_end_tick"] == r["expected_end_tick"]
    assert r["actual_plant_dead"] == r["expected_plant_dead"]
    assert r["match"], "state-history hash diverged"


def test_rejected_actions_are_logged_and_replayed(tmp_path):
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:load_step")
    s.run()
    drive(s, 40, {20: lambda ss: ss.submit_action({"cp1.start": True})})
    log = s.finalize_log()
    rejected = [r for r in log.records if not r.accepted]
    assert len(rejected) == 1
    assert rejected[0].reason == "cp1 is running, not stopped"
    assert rejected[0].tick == 20
    # it still appears in the derived scenario: the core recorded a rejection,
    # which is session state a faithful replay must reproduce
    events = to_scenario_dict(log)["events"]
    assert {"cp1.start": True} in [e.get("command") for e in events]
    print(f"\n  rejection logged verbatim: {rejected[0].reason!r}")


# ------------------------------------------------- the two silent-break modes


def test_same_tick_event_and_action_keep_their_order(tmp_path):
    """An injection and an operator action on the SAME tick.

    `Simulator.step()` applies scenario events before submitted actions, but
    replay turns both into scenario events sorted by t. The canonical 300 s /
    312 s pair never collides, so the flagship test alone would not cover this.
    """
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:cp1_trip_recovered")
    s.run()

    def both(ss):
        ss.inject_event("trip_pump", {"target": "fp2", "reason": "test"})
        ss.submit_action({"governor.load_ref_mw": 58.0})

    drive(s, 120, {60: both})
    log = s.finalize_log()
    at60 = [r for r in log.records if r.tick == 60]
    assert [r.kind for r in at60] == ["trip_pump", "action"], at60
    # and the derived scenario preserves that order at equal t
    evs = [e for e in to_scenario_dict(log)["events"] if e["t"] == 60 * DT]
    assert [e["type"] for e in evs] == ["trip_pump", "action"]

    r = verify_session(s.export(stamp="sametick"), tmp_path / "sametick.yaml")
    print(f"\n  same-tick order preserved: {[e['type'] for e in evs]}")
    print(f"  hash live {r['expected_hash'][:16]} replay {r['actual_hash'][:16]}")
    assert r["match"]


def test_exact_stamps_fire_on_their_own_tick():
    """hotwell applies an event when `ev.t <= sim.t + 1e-9`. That is safe with
    exact stamps only while sim.t is tick * dt; an accumulated sum is not, and
    was off by more than the tolerance after 30 minutes."""
    s = SimSession()
    s.load("builtin:load_step")
    s.run()
    drive(s, 5000)
    print(f"\n  sim.t after 5000 steps {s.sim.t!r}, 5000 * dt {5000 * DT!r}")
    assert s.sim.t == 5000 * DT == LogRecord(5000, "operator", "action", {}).fire_t


@pytest.mark.parametrize("kind,params", [
    ("drift", {"rate": 1e-4}), ("lag", {"tau_s": 10.0}), ("stuck", {}),
    ("bias", {"bias": 0.05}), ("noise_increase", {"factor": 5.0})])
def test_every_kind_of_instrument_fault_replays(tmp_path, kind, params):
    """Drift caught the old half-tick stamps out: it counts from the event time."""
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:load_step", {"noise": True})
    s.run()
    drive(s, 600, {200: lambda ss: ss.inject_event(
        "sensor_fault", {"target": "drum_level", "kind": kind, **params})})
    r = verify_session(s.export(stamp=kind), tmp_path / "r.yaml")
    print(f"\n  {kind}: live {r['expected_hash'][:16]} replay {r['actual_hash'][:16]}")
    assert r["match"]


def test_scripted_events_between_ticks_replay(tmp_path):
    """An event at 5.02 s is applied on the tick at 5.05 s, but its drift counts
    from 5.02 s; and an injection on that same tick comes after it."""
    (tmp_path / "off.yaml").write_text("""
name: off
init: {load_mw: 60}
events: [{t: 5.02, type: sensor_fault, target: drum_level, kind: drift, rate: 0.0001}]
end: {max_t: 60}
""")
    s = SimSession(local_scenarios=tmp_path, sessions_dir=tmp_path)
    s.load("local:off")
    s.run()
    drive(s, 600, {101: lambda ss: ss.inject_event(
        "trip_pump", {"target": "cp1"})})
    order = [(r.tick, r.kind) for r in s.log.records]
    r = verify_session(s.export(stamp="off"), tmp_path / "derived.yaml")
    print(f"\n  {order}; live {r['expected_hash'][:16]} replay {r['actual_hash'][:16]}")
    assert order == [(101, "sensor_fault"), (101, "trip_pump")]
    assert r["match"]


# ------------------------------------------------------------------- the CLI


def test_session_to_scenario_cli_is_a_gate(tmp_path):
    """§12.2 via the committed script, exit status and all."""
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:load_step")
    s.run()
    drive(s, 200, {100: lambda ss: ss.submit_action({"governor.load_ref_mw": 61.0})})
    session_path = s.export(stamp="cli")

    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "session_to_scenario.py"),
         str(session_path), "-o", str(tmp_path / "cli.yaml"), "--replay"],
        capture_output=True, text=True, cwd=REPO)
    print("\n" + proc.stdout.strip())
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "MATCH" in proc.stdout


def test_injection_on_the_same_tick_as_a_scenario_event(tmp_path):
    """The genuine collision: inject at exactly the tick the scenario fires.

    `cp1_trip_unrecovered` trips CP-1 at t = 300 s = tick 6000. An injection
    lands at the head of the unconsumed portion of the core's event list, so it
    is applied *before* the scripted event on that tick. Both must apply, and
    the derived scenario must reproduce that order — pinned here because it is
    what replay depends on.
    """
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:cp1_trip_unrecovered")
    s.run()
    # FP-1, not the standby FP-2: `_trip_pump` only acts on a running pump, so
    # tripping a standby would be a no-op and prove nothing about the collision.
    drive(s, 6100, {6000: lambda ss: ss.inject_event(
        "trip_pump", {"target": "fp1", "reason": "collision"})})

    at6000 = [(r.source, r.kind, r.payload.get("target"))
              for r in s.finalize_log().records if r.tick == 6000]
    print(f"\n  tick 6000 records: {at6000}")
    assert at6000 == [("instructor", "trip_pump", "fp1"),
                      ("scenario", "trip_pump", "cp1")], at6000
    # both actually took effect
    assert s.sim.disc.pump_modes["cp1"] == "tripped"
    assert s.sim.disc.pump_modes["fp1"] == "tripped"
    # ...and both joined the first-out record, injection first
    labels = [lbl for _, lbl in s.sim.engine.first_out]
    assert labels[:2] == ["FP1_TRIP:collision", "CP1_TRIP:overload"], labels

    r = verify_session(s.export(stamp="collide"), tmp_path / "collide.yaml")
    print(f"  hash live {r['expected_hash'][:16]} replay {r['actual_hash'][:16]}")
    assert r["match"]


def test_conflicting_same_key_actions_defer_instead_of_collapsing(tmp_path):
    """ACK-ALL sends one alarm.ack per window; last-wins would lose all but one."""
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:cp1_trip_unrecovered")
    s.run()
    # Drive into the casualty far enough that two alarms are active at once.
    drive(s, 7900)
    active = [a for a, st in s.sim.last_obs.alarms if st == "active"]
    assert len(active) >= 2, active
    for aid in active[:2]:
        s.submit_action({"alarm.ack": aid})
    s.tick()
    s.tick()
    acked = [r.payload["alarm.ack"] for r in s.log.records
             if r.kind == "action" and "alarm.ack" in r.payload]
    print(f"\n  active {active[:2]} -> acked {acked}")
    assert acked == active[:2], "both acks must survive, in order"
    assert all(r.accepted for r in s.log.records if r.kind == "action")
    states = dict(s.sim.last_obs.alarms)
    assert all(states[a] == "acknowledged" for a in active[:2])


def test_solar_day_session_replays(tmp_path):
    """Everything new in one session: optional equipment, noise, random cloud, a
    daily load, a start hour, plant faults, a procedure and gauge glasses."""
    (tmp_path / "scen").mkdir()
    (tmp_path / "scen" / "day.yaml").write_text("""
name: day
seed: 7
init: {start_hour: 9.0, mode: islanded}
daily_load: [[0, 46], [9, 56], [12, 60], [24, 46]]
events: [{t: 20.0, type: cloud, depth: 0.5, ramp_s: 10.0, duration_s: 30.0}]
end: {max_t: 600}
panel: {solar: true, battery: true}
""")
    s = SimSession(local_scenarios=tmp_path / "scen", sessions_dir=tmp_path)
    s.load("local:day", {"economizer": True, "noise": True, "clouds": 0.6, "start_hour": 11.5})
    s.run()
    drive(s, 3000, {
        100: lambda ss: ss.start_procedure("NOP-05", {"target_mw": 48}),
        200: lambda ss: ss.submit_action({"solar.limit_mw": 15.0}),
        300: lambda ss: ss.inject_event("tube_leak", {"m_dot_design": 2.0, "ramp_s": 60.0}),
        400: lambda ss: ss.inject_event("sensor_fault", {
            "target": "drum_level", "kind": "drift", "rate": 1e-4, "duration_s": 60.0}),
        500: lambda ss: ss.read_local("drum_glass"),
        600: lambda ss: ss.inject_event("trip_battery", {}),
    })
    log = s.finalize_log()
    sources = sorted({r.source for r in log.records})
    print(f"\n  {len(log.records)} records from {sources}, start {log.start_hour} h")
    assert sources == ["instructor", "operator", "procedure", "scenario"]
    assert log.start_hour == 11.5 and len(log.local_readings) == 1
    r = verify_session(s.export(stamp="day"), tmp_path / "derived.yaml")
    print(f"  hash live {r['expected_hash'][:16]} replay {r['actual_hash'][:16]}")
    assert r["match"] and r["actual_end_tick"] == 3000


def test_reading_a_glass_does_not_change_the_run(tmp_path):
    hashes = []
    for look in (False, True):
        s = SimSession(sessions_dir=tmp_path)
        s.load("builtin:load_step", {"noise": True})
        s.run()
        drive(s, 200, {n: (lambda ss: ss.read_local("da_glass"))
                       for n in (range(10, 200, 10) if look else ())})
        hashes.append(s.sim.state_history_hash)
    print(f"\n  without {hashes[0][:16]}  with 19 readings {hashes[1][:16]}")
    assert hashes[0] == hashes[1]


def test_export_mid_run_twice_is_self_consistent(tmp_path):
    """EXPORT SESSION is available while running; each file must describe itself."""
    s = SimSession(sessions_dir=tmp_path)
    s.load("builtin:load_step")
    s.run()
    drive(s, 100)
    first = SessionLog_read(s.export(stamp="a"))
    drive(s, 200)
    second = SessionLog_read(s.export(stamp="b"))
    assert first.end_tick == 100 and second.end_tick == 200
    assert first.end_state == second.end_state == ""   # neither run had ended
    assert first.state_history_hash != second.state_history_hash
    print(f"\n  export@100 {first.state_history_hash[:12]} "
          f"export@200 {second.state_history_hash[:12]}")


def SessionLog_read(path):
    from hotwell_panel.sessionlog import SessionLog
    return SessionLog.read(path)
