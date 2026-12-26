"""Session-level constants and the small pure helpers built on the contracts."""
from __future__ import annotations

from typing import Any

from hotwell.plant import load_config
from hotwell.simulator import DT

from hotwell_panel.noise import LOAD_NOISE, SENSOR_NOISE

# §3.3 lifecycle states.
NO_SCENARIO, LOADED, RUNNING, PAUSED, ENDED = (
    "no_scenario", "loaded", "running", "paused", "ended")

#: The plant the instructor can set up. Applied on LOAD, because each of these
#: constructs the simulator. A scenario may carry its own values (`panel:` block).
#: The Åström-Bell drum needs three-element feedwater (phase-1 D18); one-element
#: with it is a legitimate degraded-mode training configuration.
DEFAULT_FIDELITY: dict[str, Any] = {
    "drum_model": "astrom_bell",
    "three_element": True,
    # What the drum level transmitters see: the water alone, or the froth with its
    # steam bubbles. Shrink and swell only show on the second.
    "level_reads": "collapsed",
    "economizer": False,
    "solar": False,
    "battery": False,
    "clouds": 0.0,            # fraction of the light lost under full random cloud
    "battery_charge": 0.5,    # charge at the start, fraction of nameplate energy
    "noise": False,           # instrument and load noise (noise.py)
    "start_hour": None,       # clock time at the start [h]; None = the scenario's
}

_BOOLS = ("three_element", "economizer", "solar", "battery", "noise")


def plant_setup(*layers: dict[str, Any] | None) -> dict[str, Any]:
    """Defaults overlaid by each layer in turn, checked. Raises ValueError."""
    out = dict(DEFAULT_FIDELITY)
    for layer in layers:
        unknown = set(layer or {}) - set(out)
        if unknown:
            raise ValueError(f"unknown plant setting: {sorted(unknown)}")
        out.update(layer or {})
    if out["drum_model"] not in ("astrom_bell", "two_state"):
        raise ValueError(f"drum_model must be astrom_bell or two_state, "
                         f"got {out['drum_model']!r}")
    if out["level_reads"] not in ("collapsed", "froth"):
        raise ValueError(f"level_reads must be collapsed or froth, got {out['level_reads']!r}")
    for key in _BOOLS:
        if not isinstance(out[key], bool):
            raise ValueError(f"{key} must be true or false, got {out[key]!r}")
    if out["battery"] and not out["solar"]:
        raise ValueError("the battery needs the solar field")
    for key, lo, hi in (("clouds", 0.0, 1.0), ("battery_charge", 0.1, 0.9)):
        out[key] = float(out[key])
        if not lo <= out[key] <= hi:
            raise ValueError(f"{key} must be between {lo} and {hi}, got {out[key]}")
    if out["start_hour"] is not None:
        out["start_hour"] = float(out["start_hour"])
        if not 0.0 <= out["start_hour"] < 24.0:
            raise ValueError(f"start_hour must be in [0, 24), got {out['start_hour']}")
    return out


def build_config(fidelity: dict[str, Any]) -> dict:
    """Baseline plant config with the instructor's plant setup applied."""
    f = plant_setup(fidelity)
    cfg = load_config()
    cfg["drum"]["model"] = f["drum_model"]
    cfg["control"]["drum_level"]["three_element"] = f["three_element"]
    cfg["sensors"]["drum_level_reads"] = f["level_reads"]
    for section in ("economizer", "solar", "battery"):
        cfg[section]["enabled"] = f[section]
    cfg["solar"]["random_clouds"]["depth"] = f["clouds"]
    cfg["battery"]["charge_init"] = f["battery_charge"]
    if f["noise"]:
        cfg["sensors"]["noise"] = SENSOR_NOISE
        cfg["loads"]["noise"] = LOAD_NOISE
    return cfg


def tick_of(t: float) -> int:
    """Sim time -> tick index."""
    return int(round(t / DT))
