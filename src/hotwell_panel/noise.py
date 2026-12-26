"""Instrument and load noise the instructor can switch on.

The values are hotwell's own acceptance-run presets, QUIET_DAY_SENSOR_NOISE and
QUIET_DAY_LOAD_NOISE in its `scripts/quiet_day.py` at v0.5.0. That script is not
part of the installed package, hence the copy. hotwell calls them provisional:
plausible sizes, not calibrated instrument data. Units are the instrument's SI
units; tau is the correlation time in seconds (0 = independent samples).
"""
from __future__ import annotations

SENSOR_NOISE: dict[str, dict[str, float]] = {
    "drum_pressure": {"sigma": 1.5e4, "tau": 0.5},
    "chest_pressure": {"sigma": 1.5e4, "tau": 0.5},
    "drum_level": {"sigma": 3.0e-3, "tau": 1.0},
    "steam_flow": {"sigma": 0.3, "tau": 0.5},
    "feed_flow": {"sigma": 0.3, "tau": 0.5},
    "condensate_flow": {"sigma": 0.3, "tau": 0.5},
    "cond_pressure": {"sigma": 50.0, "tau": 0.0},
    "hotwell_level": {"sigma": 2.0e-3, "tau": 1.0},
    "da_level": {"sigma": 2.0e-3, "tau": 1.0},
    "da_pressure": {"sigma": 500.0, "tau": 0.0},
    "frequency": {"sigma": 0.005, "tau": 0.0},
    "mw_out": {"sigma": 5.0e4, "tau": 0.0},
    "cp1_current": {"sigma": 0.5, "tau": 0.0},
    "cp2_current": {"sigma": 0.5, "tau": 0.0},
    "fp1_current": {"sigma": 1.0, "tau": 0.0},
    "fp2_current": {"sigma": 1.0, "tau": 0.0},
    "fw_valve_pos": {"sigma": 0.002, "tau": 0.0},
    "throttle_pos": {"sigma": 0.002, "tau": 0.0},
    "firing_rate": {"sigma": 0.002, "tau": 0.0},
    "da_lcv_pos": {"sigma": 0.002, "tau": 0.0},
    "fp1_npsh_margin": {"sigma": 0.03, "tau": 0.0},
    "fp2_npsh_margin": {"sigma": 0.03, "tau": 0.0},
    # 0.4.0 M5b instruments
    "makeup_flow": {"sigma": 0.05, "tau": 0.0},
    "makeup_valve_pos": {"sigma": 0.002, "tau": 0.0},
    "cp1_npsh_margin": {"sigma": 0.03, "tau": 0.0},
    "cp2_npsh_margin": {"sigma": 0.03, "tau": 0.0},
    # hotwell spill valve instruments (mirroring makeup)
    "spill_flow": {"sigma": 0.05, "tau": 0.0},
    "spill_valve_pos": {"sigma": 0.002, "tau": 0.0},
    # optional equipment (ignored by a plant without it)
    "sunlight": {"sigma": 5.0, "tau": 1.0},
    "solar_power": {"sigma": 5.0e4, "tau": 0.0},
    "bus_load": {"sigma": 5.0e4, "tau": 0.0},
    "battery_power": {"sigma": 5.0e4, "tau": 0.0},
    "battery_charge": {"sigma": 5.0e-4, "tau": 0.0},
}

LOAD_NOISE = {
    "nonvital": {"sigma_w": 3.0e5, "tau": 120.0},
    "vital": {"sigma_w": 5.0e4, "tau": 300.0},
}
