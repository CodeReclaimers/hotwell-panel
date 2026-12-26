"""SimSession: the only owner of the `hotwell` Simulator (§2).

WebSocket handlers never touch the simulator. They enqueue, and the real-time
loop drains the queue at a tick boundary — so an operator action is applied at
exactly the same point in the step sequence as a scenario `action` event, and
carries a sim tick rather than a wall-clock time. That is what makes a live
session reduce to a scenario file (§1, §3.4).

This class is deliberately synchronous: `tick()` is a plain method the asyncio
loop in `server.py` calls at 20 Hz, and the replay tests drive it directly with
no event loop at all.
"""
from __future__ import annotations

from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Any

from hotwell import __version__ as HOTWELL_VERSION
from hotwell.scenario import ScenarioEvent, load_scenario
from hotwell.simulator import DT, Simulator

from hotwell_panel import injection, sessionlog, telemetry
from hotwell_panel import scenarios as scenario_catalog
from hotwell_panel.contracts import Contract, contract
from hotwell_panel.displayunits import feet, inches
from hotwell_panel.events import EventSynthesizer, soe_line
from hotwell_panel.procedures import BackgroundOperator
from hotwell_panel.protocol import ActionResult, Event, Frame
from hotwell_panel.sessionlog import (
    ACTION,
    INSTRUCTOR,
    OPERATOR,
    PROCEDURE,
    SCENARIO,
    LogRecord,
    SessionLog,
)
from hotwell_panel.simconfig import (
    DEFAULT_FIDELITY,
    ENDED,
    LOADED,
    NO_SCENARIO,
    PAUSED,
    RUNNING,
    build_config,
    plant_setup,
    tick_of,
)

__all__ = ["SimSession", "DEFAULT_FIDELITY", "build_config",
           "tick_of", "NO_SCENARIO", "LOADED", "RUNNING", "PAUSED", "ENDED"]


#: Events kept for a browser that connects mid-run, besides every first-out.
RECENT_EVENTS = 500


class SimSession:
    """Owns the simulator, the action queue, the session log, and time control."""

    def __init__(self, local_scenarios: Path | None = None,
                 sessions_dir: Path | None = None) -> None:
        self.local_scenarios = local_scenarios
        self.sessions_dir = sessions_dir or Path("sessions")
        self.contract: Contract = contract()
        self.sim: Simulator | None = None
        self.state = NO_SCENARIO
        self.speed = 1
        self.fidelity = dict(DEFAULT_FIDELITY)
        self.scenario_ref = ""
        self.log: SessionLog | None = None
        self._queue: list[tuple[str, Any, str]] = []   # (kind, payload, source)
        self.operator: BackgroundOperator | None = None
        self._recent: deque[Event] = deque(maxlen=RECENT_EVENTS)
        self._first_outs: list[Event] = []
        self._synth: EventSynthesizer | None = None
        self._missed_deadlines = 0
        self._end_reason = ""   # why the scenario ended; "" while still runnable

    # ------------------------------------------------------------- lifecycle

    def load(self, ref: str, fidelity: dict[str, Any] | None = None) -> None:
        """Construct a fresh Simulator at t=0, frozen (§3.3). Reset = reload.

        `fidelity` is laid over the scenario's own plant (its `panel:` block);
        None keeps the current one for a reload of the same scenario. Nothing
        changes if any part of this fails: the running plant stays.
        """
        resource = scenario_catalog.resolve(ref, self.local_scenarios)
        if fidelity is None and ref == self.scenario_ref:
            setup = plant_setup(self.fidelity)
        else:
            setup = plant_setup(scenario_catalog.plant_of(resource), fidelity)
        sc = load_scenario(resource)
        if setup["start_hour"] is not None:
            sc = replace(sc, start_hour=setup["start_hour"])
            if sc.daily_load:         # the curve gives the load at that hour
                sc = replace(sc, load_mw=sc.load_at(sc.start_hour))
        sim = Simulator(build_config(setup), scenario=sc)
        sim.initialize_steady_state(sc.load_mw)

        self.sim = sim
        self.fidelity = setup
        self.scenario_ref = ref
        self.contract = contract(frozenset(sim.options))
        self.state = LOADED
        self._queue.clear()
        self._recent.clear()
        self._first_outs.clear()
        self._end_reason = ""
        self.operator = BackgroundOperator(sim)
        self._synth = EventSynthesizer(self.contract.table)
        self._synth.prime(sim)
        self.log = SessionLog(
            scenario_ref=ref, scenario_name=sc.name, seed=sim.seed,
            load_mw=sc.load_mw, mode=sc.mode, fidelity=dict(setup),
            hotwell_version=HOTWELL_VERSION, start_hour=sc.start_hour,
            daily_load=[list(p) for p in sc.daily_load or ()])

    def reset(self) -> None:
        """Reset is reload — no snapshot/restore machinery exists (§15)."""
        if not self.scenario_ref:
            raise RuntimeError("no scenario to reset to")
        self.load(self.scenario_ref)

    def run(self) -> None:
        if self.state in (LOADED, PAUSED):
            self.state = RUNNING

    def pause(self) -> None:
        if self.state == RUNNING:
            self.state = PAUSED

    def set_speed(self, speed: int) -> None:
        self.speed = int(speed)

    # ----------------------------------------------------------- submission

    def submit_action(self, command: dict[str, Any],
                      source: str = OPERATOR) -> None:
        """Queue an operator action; applied at the next tick boundary."""
        self._queue.append((ACTION, dict(command), source))

    def inject_event(self, etype: str, params: dict[str, Any]) -> None:
        """Queue a live casualty insertion (instructor station, §9).

        Raises `injection.InjectionError` for one this plant cannot take.
        """
        self._require_live()
        self._queue.append((etype, injection.resolve(self.sim, etype, params), INSTRUCTOR))

    def start_procedure(self, proc_id: str, params: dict[str, Any]) -> None:
        """Hand a procedure to the background operator. Raises ValueError."""
        self._require_live()
        self.operator.start(proc_id, params)

    def stop_procedure(self) -> list[Event]:
        """Take the plant back from the background operator."""
        self._require_live()
        status = self.operator.status()
        self.operator.stop()
        if status is None:
            return []
        return self._remember([self._procedure_event(
            status["id"] or "PROCEDURE", status["step"], "stopped", "taken over by hand")])

    def read_local(self, name: str) -> Event:
        """Someone walks to a gauge glass and reads it. Not an input to the plant:
        it is noted in the session file, but a replay does not need it."""
        if self.sim is None:
            raise RuntimeError("no scenario loaded")
        r = self.sim.read_local(name)
        self.log.local_readings.append(
            {"t": r.t, "name": r.name, "value": r.value, "off_scale": r.off_scale})
        if r.value is None:
            shown = f"OFF SCALE {r.off_scale.upper()}"
        elif name == "drum_glass":
            shown = f"{inches(r.value):+.1f} IN"
        else:
            shown = f"{feet(r.value):+.2f} FT"
        return self._remember([Event(
            tick=tick_of(r.t), t=r.t, kind="local", id=name, state="read",
            text=soe_line("LOCAL", name.upper(), shown),
            detail={"value": r.value, "off_scale": r.off_scale, "shown": shown})])[0]

    def _require_live(self) -> None:
        if self.sim is None:
            raise RuntimeError("no scenario loaded")
        if self.state == ENDED:
            raise RuntimeError("the scenario has ended; reset or load another")

    # ---------------------------------------------------------------- stepping

    def tick(self) -> tuple[Frame | None, list[Event], list[ActionResult]]:
        """One wall tick: `speed` sim steps, one frame, all events between."""
        events: list[Event] = []
        results: list[ActionResult] = []
        if self.state != RUNNING:
            return None, events, results
        for _ in range(self.speed):
            evs, res = self._step_once()
            events += evs
            results += res
            if self.state != RUNNING:
                break
        return self.frame(), events, results

    def _step_once(self) -> tuple[list[Event], list[ActionResult]]:
        sim = self.sim
        assert sim is not None and self.log is not None and self._synth is not None
        # `Simulator` accepts scenario=None, but this session type always loads
        # one; the event splice and the consumed-event slice below both assume
        # it. Fail here with a clear message rather than an AttributeError deep
        # in the hot loop if free-play is ever added.
        assert sim.scenario is not None, "SimSession requires a loaded scenario"
        tick = tick_of(sim.t)          # events/actions stamp to the PRE-step tick
        background = self.operator.tick()
        if background:
            self._queue.append((ACTION, background, PROCEDURE))
        injected, actions, sources = self._drain()
        if injected:
            self._insert_events(injected)
        idx0 = sim._event_idx          # see HANDOFF: proposed core API
        n_rejected = len(sim.rejected)

        obs = sim.step(actions or None)

        self._log_scenario_events(tick, sim.scenario.events[idx0:sim._event_idx],
                                  injected)
        results = self._log_actions(tick, actions, sources,
                                    sim.rejected[n_rejected:])
        events = self._synth.diff(sim, tick_of(sim.t))
        events += [self._action_event(r) for r in results]
        events += [self._procedure_event(e.proc_id, e.step_id, e.outcome, e.text)
                   for e in self.operator.new_entries()]
        self._remember(events)
        self.log.end_tick = tick_of(sim.t)
        if obs.envelope_exit is not None:
            self.state = ENDED
            self._end_reason = "envelope_exit"
        elif obs.plant_dead:
            self.state = ENDED
            self._end_reason = "plant_dead"
        elif sim.scenario is not None and sim.t >= sim.scenario.max_t - 0.5 * DT:
            self.state = ENDED
            self._end_reason = "max_t"
        return events, results

    def _drain(self) -> tuple[list[ScenarioEvent], dict[str, Any], dict[str, str]]:
        """Empty the queue into (injected events, action dict, sources).

        `Simulator.step()` accepts one flat action dict per step, so two
        submissions of the same key with *different* values cannot both be
        applied this tick. Rather than collapsing them — which would silently
        drop one — the conflicting submission and everything queued behind it
        are deferred to the next tick, in order.

        This is not hypothetical: ACK-ALL sends one `alarm.ack` per flashing
        window, and last-wins would acknowledge exactly one of them. Deferral
        also keeps each ack on its own tick in the session log, so replay
        reproduces them individually.
        """
        injected: list[ScenarioEvent] = []
        actions: dict[str, Any] = {}
        sources: dict[str, str] = {}
        deferred: list[tuple[str, Any, str]] = []
        t = self.sim.t if self.sim else 0.0
        for kind, payload, source in self._queue:
            if kind != ACTION:
                injected.append(ScenarioEvent(t=t, type=kind, params=payload))
                continue
            hold: dict[str, Any] = {}
            for key, value in payload.items():
                # Once anything is held back, later actions wait too, so the
                # operator's ordering is never rearranged.
                if deferred or hold or (key in actions and actions[key] != value):
                    hold[key] = value
                else:
                    actions[key] = value
                    sources[key] = source
            if hold:
                deferred.append((ACTION, hold, source))
        self._queue = deferred
        return injected, actions, sources

    def _insert_events(self, evs: list[ScenarioEvent]) -> None:
        """Splice injected events in ahead of the scenario's events for now or later.

        They carry t = now. A scripted time between two ticks can already be past
        and still unapplied; those stay in front, so the sequence stays sorted,
        a replay (which sorts) keeps the order, and the core's own `_apply_scenario_events`
        applies them — the panel never reimplements event semantics.

        This reads `Simulator._event_idx`, a private attribute. A public
        `Simulator.inject_event()` is proposed in HANDOFF.md.
        """
        sim = self.sim
        items = list(sim.scenario.events)
        at = sim._event_idx
        while at < len(items) and items[at].t < sim.t:
            at += 1
        items[at:at] = evs
        sim.scenario = replace(sim.scenario, events=tuple(items))

    # ------------------------------------------------------------- logging

    def _log_scenario_events(self, tick: int, consumed, injected) -> None:
        """Record the events the core actually applied, in application order."""
        injected_ids = {id(e) for e in injected}
        for ev in consumed:
            self.log.records.append(LogRecord(
                tick=tick,
                source=INSTRUCTOR if id(ev) in injected_ids else SCENARIO,
                kind=ev.type, payload=dict(ev.params), event_t=ev.t))

    def _log_actions(self, tick: int, actions: dict[str, Any],
                     sources: dict[str, str], new_rejections) -> list[ActionResult]:
        """Record each submitted action with the core's own verdict."""
        reasons = {k: r.reason for r in new_rejections for k in r.action}
        results: list[ActionResult] = []
        for key, value in actions.items():
            reason = reasons.get(key, "")
            accepted = key not in reasons
            self.log.records.append(LogRecord(
                tick=tick, source=sources.get(key, OPERATOR), kind=ACTION,
                payload={key: value}, accepted=accepted, reason=reason))
            results.append(ActionResult(
                tick=tick, t=tick * DT, command={key: value},
                accepted=accepted, reason=reason,
                source=sources.get(key, OPERATOR)))
        return results

    def _action_event(self, r: ActionResult) -> Event:
        key = next(iter(r.command))
        verdict = "ACCEPTED" if r.accepted else f"REJECTED: {r.reason}"
        return Event(
            tick=r.tick, t=r.t, kind="action", id=key,
            state="accepted" if r.accepted else "rejected",
            text=soe_line("ACTION", key, verdict),
            detail={"command": r.command, "source": r.source})

    def _procedure_event(self, proc_id: str, step: str, outcome: str, text: str) -> Event:
        t = self.sim.t
        return Event(
            tick=tick_of(t), t=t, kind="procedure", id=proc_id, state=outcome,
            text=soe_line("NOP", proc_id, f"{outcome.upper()}: {text}"),
            detail={"step": step})

    def _remember(self, events: list[Event]) -> list[Event]:
        for e in events:
            (self._first_outs if e.kind == "first_out" else self._recent).append(e)
        return events

    @property
    def recent_events(self) -> list[Event]:
        """For a browser joining mid-run: every first-out, and the latest others."""
        return sorted([*self._first_outs, *self._recent], key=lambda e: e.tick)

    # ------------------------------------------------------------- reporting

    def status(self) -> dict[str, Any]:
        sim = self.sim
        return {
            "state": self.state,
            "speed": self.speed,
            "scenario_ref": self.scenario_ref,
            "scenario_name": self.log.scenario_name if self.log else "",
            "fidelity": dict(self.fidelity),
            "seed": sim.seed if sim else None,
            "tick": tick_of(sim.t) if sim else 0,
            "t": sim.t if sim else 0.0,
            "dt": DT,
            "max_t": sim.scenario.max_t if sim and sim.scenario else 0.0,
            "missed_deadlines": self._missed_deadlines,
            "end_reason": self._end_reason,
            "clock_hour": sim.clock_hour if sim else None,
            "procedure": self.operator.status() if self.operator else None,
        }

    def frame(self) -> Frame | None:
        sim = self.sim
        if sim is None or sim.last_obs is None:
            return None
        obs = sim.last_obs
        return Frame(
            tick=tick_of(sim.t), t=sim.t,
            values=dict(obs.values),
            indications=dict(obs.indications),
            alarms=dict(obs.alarms),
            status=self.status(),
            loops=telemetry.loop_state(sim),
            audit=telemetry.audit_block(sim),
        )

    def note_missed_deadline(self) -> None:
        """Wall-clock overrun. Determinism is unaffected — dt never changes."""
        self._missed_deadlines += 1

    # -------------------------------------------------------------- export

    def finalize_log(self) -> SessionLog:
        """Stamp the log with the state as of now (safe to call repeatedly)."""
        assert self.log is not None and self.sim is not None
        return sessionlog.finalize(self.log, self.sim, self._end_reason,
                                   tick_of(self.sim.t))

    def export(self, stamp: str | None = None) -> Path:
        """Write the session file (§3.4)."""
        log = self.finalize_log()
        return log.write(sessionlog.session_path(log, self.sessions_dir, stamp))
