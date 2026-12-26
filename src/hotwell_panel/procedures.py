"""The background operator: hotwell's normal procedures, on request.

hotwell ships its operating procedures (NOP-01 to NOP-05) as data, with a runner
that carries them out from the panel readings alone. The board offers them two
ways: as text to follow by hand, or done by this operator. Its actions enter the
session queue like anyone else's, so they are logged and replay the same way.
"""
from __future__ import annotations

from typing import Any

from hotwell.plant import PUMP_NAMES
from hotwell.procedures import LogEntry, Procedure, ProcedureRunner, load_procedures
from hotwell.simulator import Simulator


def _conditions(rows: list[dict]) -> str:
    ops = {"lt": "<", "gt": ">", "le": "<=", "ge": ">="}
    return "; ".join(
        f"{c['signal']} {ops[c['op']]} {c['value']:g}" if "signal" in c
        else f"{c['indication']} is {'on' if c['eq'] else 'off'}" for c in rows)


def _step(s: dict[str, Any]) -> dict[str, str]:
    detail = ""
    if s.get("wait_for"):
        detail = f"within {s['within']:g} s: {_conditions(s['wait_for'])}"
    elif "hold" in s:
        detail = f"after {s['hold']:g} s: {_conditions(s.get('check', []))}"
    return {"id": s.get("id", ""), "text": s.get("text", ""), "detail": detail}


def _param(name: str, default: Any) -> dict[str, Any]:
    if isinstance(default, str):
        same_kind = [p for p in PUMP_NAMES if p[:2] == default[:2]]
        return {"name": name, "kind": "choice", "choices": same_kind,
                "default": default, "unit": ""}
    return {"name": name, "kind": "number", "choices": [], "default": default,
            "unit": "MW" if name.endswith("_mw") else ""}


def _document(p: Procedure) -> dict[str, Any]:
    """One procedure for the client. Texts keep their {placeholders}."""
    raw = p.raw
    return {
        "id": p.id, "title": p.title, "purpose": p.purpose,
        "params": [_param(k, v) for k, v in p.params.items()],
        "applies_when": _conditions(raw.get("applies_when", [])),
        "steps": [_step(s) for s in raw["steps"]],
        "contingencies": [{**_step(s), "id": cid}
                          for cid, s in (raw.get("contingencies") or {}).items()],
    }


class BackgroundOperator:
    """One runner per loaded scenario."""

    def __init__(self, sim: Simulator) -> None:
        self._sim = sim
        self.procedures = load_procedures(options=sim.options)
        self.stop()

    def documents(self) -> list[dict[str, Any]]:
        return [_document(p) for p in self.procedures.values()]

    def start(self, proc_id: str, params: dict[str, Any]) -> None:
        """Queue a procedure. Raises ValueError with the reason if it cannot run."""
        proc = self.procedures.get(proc_id)
        if proc is None:
            raise ValueError(f"this plant has no procedure {proc_id!r}")
        unknown = set(params) - set(proc.params)
        if unknown:
            raise ValueError(f"{proc_id}: unknown parameter {sorted(unknown)}")
        params = {k: v if isinstance(proc.params[k], str) else float(v)
                  for k, v in params.items()}
        # Pumps come as a pair to swap; the runner would accept the same one twice.
        pumps = [v for v in {**proc.params, **params}.values() if isinstance(v, str)]
        if len(set(pumps)) < len(pumps):
            raise ValueError(f"{proc_id}: choose two different pumps")
        if any(v not in PUMP_NAMES for v in pumps):
            raise ValueError(f"{proc_id}: no such pump in {pumps}")
        self._runner.start(proc_id, params, self._sim.t)

    def stop(self) -> None:
        """Abandon the procedure in progress and any queued behind it."""
        self._runner = ProcedureRunner(self.procedures, self._sim.streams)
        self._seen = 0

    def tick(self) -> dict[str, Any]:
        """The actions to submit this step."""
        if not self._runner.busy:
            return {}
        return self._runner.tick(self._sim.last_obs, self._sim.loop_state(), self._sim.t)

    def new_entries(self) -> list[LogEntry]:
        """Shift-log entries since the last call."""
        new = self._runner.log[self._seen:]
        self._seen = len(self._runner.log)
        return new

    def status(self) -> dict[str, str] | None:
        """What the operator is doing, or None when idle."""
        if not self._runner.busy:
            return None
        log = self._runner.log
        return ({"id": log[-1].proc_id, "step": log[-1].step_id, "text": log[-1].text}
                if log else {"id": "", "step": "", "text": "starting"})
