"""Build the `hello` message: everything static a client needs (§4).

Kept separate from the server so the contents are testable without a socket.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from hotwell import __version__ as HOTWELL_VERSION
from hotwell.local import LOCAL_SPEC

from hotwell_panel import injection
from hotwell_panel import scenarios as scenario_catalog
from hotwell_panel.displayunits import units_for
from hotwell_panel.protocol import PROTOCOL_VERSION, Hello, encode
from hotwell_panel.session import SimSession


def annunciator_windows(session: SimSession) -> list[dict[str, Any]]:
    """One entry per protection-table condition — the annunciator window list.

    Setpoints ride along so the client can render them without a second source;
    the protection table remains the only place they are defined.
    """
    return [{
        "id": c.id,
        "legend": list(c.legend),
        "signal": c.signal,
        "op": c.op,
        "setpoint": c.setpoint,
        "reseat": c.reseat,
        "delay": c.delay,
        "latching": c.latching,
        "actions": list(c.actions),
        "is_trip": c.is_trip,
        "target": c.target,
    } for c in session.contract.table.conditions]


def build(session: SimSession, local_scenarios: Path | None = None,
          gauge_faces: dict[str, str] | None = None,
          manifest: dict[str, Any] | None = None) -> Hello:
    """Assemble the hello for the current session state."""
    scenario_info = None
    if session.log is not None:
        scenario_info = {
            "ref": session.scenario_ref,
            "name": session.log.scenario_name,
            "seed": session.log.seed,
            "load_mw": session.log.load_mw,
            "mode": session.log.mode,
            "max_t": session.sim.scenario.max_t if session.sim else 0.0,
            "start_hour": session.log.start_hour,
        }
    contract = session.contract
    return Hello(
        protocol_version=PROTOCOL_VERSION,
        hotwell_version=HOTWELL_VERSION,
        scenario=scenario_info,
        fidelity=dict(session.fidelity),
        status=session.status(),
        obs_spec=[asdict(s) for s in contract.instruments],
        obs_spec_digest=contract.digest,
        action_schema=[asdict(a) for a in contract.actions],
        display_units=units_for(contract.instrument_names),
        annunciator=annunciator_windows(session),
        scenarios=scenario_catalog.discover(local_scenarios),
        gauge_faces=gauge_faces or {},
        manifest=manifest or {},
        injectables=injection.describe(session.sim) if session.sim else [],
        procedures=session.operator.documents() if session.operator else [],
        local_indicators=[{"name": s.name, "lo": s.lo, "hi": s.hi,
                           "description": s.description} for s in LOCAL_SPEC],
        recent_events=[encode(e) for e in session.recent_events],
    )
