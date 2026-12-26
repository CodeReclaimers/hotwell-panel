"""Session log and its reduction to a plain scenario (§3.4) — contract-grade.

Every applied action *and* every scenario event, operator- or
instructor-originated, is recorded with the sim tick it was applied on. The log
is therefore a complete, ordered description of everything that entered the
simulator from outside, which is what makes a live session replayable
bit-identically headlessly.

The generated scenario is built **entirely from the log**, not from the original
scenario file plus a diff. That removes the ordering hazard the core would
otherwise create: `Simulator.step()` applies scenario events before submitted
actions, so on a tick carrying both, a naive merge can reorder them. Because
`load_scenario` sorts events with a *stable* sort, replaying the log in log
order reproduces the live application order exactly, including within a tick.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from hotwell.simulator import DT

SCENARIO = "scenario"
OPERATOR = "operator"
INSTRUCTOR = "instructor"
PROCEDURE = "procedure"      # the background operator
ACTION = "action"


@dataclass
class LogRecord:
    """One thing that entered the simulator from outside, at one tick."""

    tick: int
    source: str            # scenario | operator | instructor | procedure
    kind: str              # 'action', or a hotwell scenario event type
    payload: dict[str, Any]
    accepted: bool = True
    reason: str = ""       # rejection reason, verbatim from the core
    event_t: float | None = None   # a scenario event's own time, maybe between ticks

    @property
    def t(self) -> float:
        """Exact tick time."""
        return self.tick * DT

    @property
    def fire_t(self) -> float:
        """The time to stamp into a replay scenario.

        The event's own time if it has one, else exactly ``tick * dt``, which is
        what hotwell's `sim.t` is since 0.5.0. It has to be exact: a drifting
        instrument fault counts from its event's timestamp, not from the step
        that applied it. (Up to 0.4.1 `sim.t` accumulated rounding error, and
        this was half a tick early to be safe against it.)
        """
        return self.t if self.event_t is None else self.event_t


@dataclass
class SessionLog:
    """Everything needed to reconstruct and verify a session."""

    scenario_ref: str
    scenario_name: str
    seed: int
    load_mw: float
    mode: str
    fidelity: dict[str, Any]
    hotwell_version: str
    records: list[LogRecord] = field(default_factory=list)
    end_tick: int = 0
    end_state: str = ""
    plant_dead: bool = False
    state_history_hash: str = ""
    start_hour: float = 0.0                     # clock time at t = 0 [h]
    daily_load: list[list[float]] = field(default_factory=list)   # [[hour, MW]]
    #: gauge-glass readings, which are not inputs: reading one changes nothing
    local_readings: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session": {
                "scenario_ref": self.scenario_ref,
                "scenario_name": self.scenario_name,
                "seed": self.seed,
                "load_mw": self.load_mw,
                "mode": self.mode,
                "hotwell_version": self.hotwell_version,
                "dt": DT,
                "start_hour": self.start_hour,
                "daily_load": self.daily_load,
            },
            "fidelity": dict(self.fidelity),
            "end": {
                "tick": self.end_tick,
                "t": self.end_tick * DT,
                "state": self.end_state,
                "plant_dead": self.plant_dead,
                "state_history_hash": self.state_history_hash,
            },
            "records": [asdict(r) for r in self.records],
            "local_readings": list(self.local_readings),
        }

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False))
        return path

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SessionLog:
        s, e = raw["session"], raw["end"]
        return cls(
            scenario_ref=s["scenario_ref"], scenario_name=s["scenario_name"],
            seed=int(s["seed"]), load_mw=float(s["load_mw"]),
            mode=s.get("mode", "islanded"), fidelity=raw.get("fidelity", {}),
            hotwell_version=s.get("hotwell_version", ""),
            records=[LogRecord(**r) for r in raw.get("records", ())],
            end_tick=int(e["tick"]), end_state=e.get("state", ""),
            plant_dead=bool(e.get("plant_dead", False)),
            state_history_hash=e.get("state_history_hash", ""),
            start_hour=float(s.get("start_hour", 0.0)),
            daily_load=s.get("daily_load") or [],
            local_readings=raw.get("local_readings") or [],
        )

    @classmethod
    def read(cls, path: str | Path) -> SessionLog:
        return cls.from_dict(yaml.safe_load(Path(path).read_text()))


def to_scenario_dict(log: SessionLog) -> dict[str, Any]:
    """Reduce a session log to a plain `hotwell` scenario dict (§3.4).

    Emitted in log order with the times of `LogRecord.fire_t`. `load_scenario`'s sort
    is stable, so same-tick records keep the order the live session applied them.
    """
    events: list[dict[str, Any]] = []
    for r in log.records:
        ev: dict[str, Any] = {"t": r.fire_t, "type": r.kind}
        if r.kind == ACTION:
            ev["command"] = dict(r.payload)
        else:
            ev.update(r.payload)
        events.append(ev)
    init: dict[str, Any] = {"mode": log.mode, "start_hour": log.start_hour}
    if not log.daily_load:           # otherwise the curve gives the starting load
        init["load_mw"] = log.load_mw
    out = {
        "name": f"{log.scenario_name}_replay",
        "seed": log.seed,
        "init": init,
        "events": events,
        "end": {"max_t": log.end_tick * DT},
    }
    if log.daily_load:
        out["daily_load"] = log.daily_load
    return out


def write_scenario(log: SessionLog, path: str | Path) -> Path:
    """Write the derived scenario YAML."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"# Derived from session '{log.scenario_name}' by session_to_scenario.py.\n"
        f"# Replaying this against hotwell {log.hotwell_version} with the fidelity\n"
        f"# config below must reproduce state-history hash:\n"
        f"#   {log.state_history_hash}\n"
        f"# fidelity: {log.fidelity}\n"
    )
    path.write_text(header + yaml.safe_dump(to_scenario_dict(log), sort_keys=False))
    return path


def finalize(log: SessionLog, sim, end_reason: str, tick: int) -> SessionLog:
    """Stamp a log with the state as of *now*.

    Safe to call repeatedly mid-run — the instructor's EXPORT SESSION does
    exactly that — so every field is recomputed rather than filled in once. A
    stale `end_state` beside a moved `end_tick` would misdescribe the file.
    """
    log.end_tick = tick
    log.plant_dead = bool(sim.disc.plant_dead)
    log.state_history_hash = sim.state_history_hash
    log.end_state = end_reason
    return log


def session_path(log: SessionLog, sessions_dir: Path,
                 stamp: str | None = None) -> Path:
    """`sessions/<timestamp>_<scenario>.session.yaml` (§3.4)."""
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    return Path(sessions_dir) / f"{stamp}_{log.scenario_name}.session.yaml"
