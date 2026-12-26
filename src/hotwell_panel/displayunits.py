"""SI -> US customary display conversion (§5.1). Panel layer only.

`hotwell` is SI throughout and stays that way; everything here is presentation.
Every conversion is **affine** (``display = si * scale + offset``), so the table
ships to the browser in `hello` and the client applies it mechanically without
knowing any plant physics (§1).

Two entries are *derived* rather than sensed: the tachometer reads shaft RPM off
the same signal the frequency meter uses (2-pole machine, 60 Hz = 3600 RPM), and
saturation temperature is a placard value. Each carries a ``source`` naming the
instrument it is computed from.
"""
from __future__ import annotations

from typing import Any

from hotwell.units import (
    ATM_PA,
    FEET,
    INCHES,
    INHG_VAC,
    KG_PER_LB,
    KLB_HR,
    M_PER_FT,
    M_PER_IN,
    MW,
    PA_PER_INHG,
    PA_PER_PSI,
    PERCENT,
    PSIG,
    Customary,
)

POLES = 2  # 2-pole machine: 60 Hz -> 3600 RPM


def psig(p_abs_pa: float) -> float:
    """Absolute Pa -> gauge psi."""
    return (p_abs_pa - ATM_PA) / PA_PER_PSI


def inhg_vacuum(p_abs_pa: float) -> float:
    """Absolute Pa -> inches of mercury of VACUUM (higher = better, §5.1)."""
    return (ATM_PA - p_abs_pa) / PA_PER_INHG


def inches(m: float) -> float:
    return m / M_PER_IN


def feet(m: float) -> float:
    return m / M_PER_FT


def klb_per_hr(kg_s: float) -> float:
    return kg_s * 3600.0 / KG_PER_LB / 1000.0


def rpm(hz: float) -> float:
    """Electrical Hz -> shaft RPM for a 2-pole machine."""
    return hz * 120.0 / POLES


def degf_from_degc(c: float) -> float:
    return c * 9.0 / 5.0 + 32.0


def degf_from_k(k: float) -> float:
    return degf_from_degc(k - 273.15)


def _affine(unit: str, scale: float, offset: float, lo: float, hi: float,
            decimals: int, label: str, source: str | None = None) -> dict[str, Any]:
    d = {"unit": unit, "scale": scale, "offset": offset,
         "lo": lo, "hi": hi, "decimals": decimals, "label": label}
    if source:
        d["source"] = source
    return d


def _of(c: Customary) -> tuple[float, float]:
    return c.scale, c.offset


#: hotwell owns the conversion factors (`hotwell.units`); this module adds what a
#: gauge needs on top of them: face range, legend and number of decimals.
_PSIG, _INHG_VAC, _IN, _FT, _KLBH, _MW, _PCT = map(
    _of, (PSIG, INHG_VAC, INCHES, FEET, KLB_HR, MW, PERCENT))


def display_table(cp_rated_a: float = 60.0, fp_rated_a: float = 400.0
                  ) -> dict[str, dict[str, Any]]:
    """The full instrument -> display descriptor table shipped in `hello`.

    Pump currents read as percent of rated amps (§5.1), so the rated values come
    from the plant config rather than being hard-coded into a gauge face.
    """
    t: dict[str, dict[str, Any]] = {
        # --- pressures -----------------------------------------------------
        "drum_pressure": _affine("PSIG", *_PSIG, 0, 1800, 0, "DRUM PRESS"),
        "chest_pressure": _affine("PSIG", *_PSIG, 0, 1800, 0, "CHEST PRESS"),
        "da_pressure": _affine("PSIG", *_PSIG, 0, 30, 1, "DA PRESS"),
        # Condenser gauge reads VACUUM: higher is better, so the scale is
        # negative and the face runs 0..30 inHg with normal near the top.
        "cond_pressure": _affine("INHG VAC", *_INHG_VAC, 0, 30, 1, "COND VAC"),
        # --- levels --------------------------------------------------------
        "drum_level": _affine("INCHES", *_IN, -15, 15, 1, "DRUM LEVEL"),
        "hotwell_level": _affine("INCHES", *_IN, -40, 60, 0, "HOTWELL LVL"),
        "da_level": _affine("INCHES", *_IN, -100, 40, 0, "DA LEVEL"),
        # --- flows ---------------------------------------------------------
        "steam_flow": _affine("KLB/HR", *_KLBH, 0, 1200, 0, "STEAM FLOW"),
        "feed_flow": _affine("KLB/HR", *_KLBH, 0, 1200, 0, "FEED FLOW"),
        "condensate_flow": _affine("KLB/HR", *_KLBH, 0, 1200, 0, "COND FLOW"),
        # --- electrical ----------------------------------------------------
        # 50-70 Hz is MANDATED (§5.1): the face must span the 66 Hz overspeed
        # trip. Do not "improve" this to 55-65.
        "frequency": _affine("HZ", 1.0, 0.0, 50, 70, 2, "FREQUENCY"),
        "mw_out": _affine("MW", *_MW, 0, 75, 1, "GEN OUTPUT"),
        # --- valve / firing positions --------------------------------------
        "fw_valve_pos": _affine("PERCENT", *_PCT, 0, 100, 0, "FEED REG VLV"),
        "throttle_pos": _affine("PERCENT", *_PCT, 0, 100, 0, "THROTTLE"),
        "firing_rate": _affine("PERCENT", *_PCT, 0, 100, 0, "FIRING RATE"),
        "da_lcv_pos": _affine("PERCENT", *_PCT, 0, 100, 0, "DA LCV"),
        # --- pump motor currents, percent of rated -------------------------
        "cp1_current": _affine("% RATED", 100.0 / cp_rated_a, 0.0, 0, 125, 0,
                               "CP-1 AMPS"),
        "cp2_current": _affine("% RATED", 100.0 / cp_rated_a, 0.0, 0, 125, 0,
                               "CP-2 AMPS"),
        "fp1_current": _affine("% RATED", 100.0 / fp_rated_a, 0.0, 0, 125, 0,
                               "FP-1 AMPS"),
        "fp2_current": _affine("% RATED", 100.0 / fp_rated_a, 0.0, 0, 125, 0,
                               "FP-2 AMPS"),
        # --- pump suction margin -------------------------------------------
        # §5.1's table has no row for NPSH margin; feet is the period-correct
        # unit for a US plant. Recorded as a plan gap in HANDOFF.md.
        "fp1_npsh_margin": _affine("FEET", *_FT, -15, 50, 1, "FP-1 NPSH"),
        "fp2_npsh_margin": _affine("FEET", *_FT, -15, 50, 1, "FP-2 NPSH"),
        "cp1_npsh_margin": _affine("FEET", *_FT, -15, 50, 1, "CP-1 NPSH"),
        "cp2_npsh_margin": _affine("FEET", *_FT, -15, 50, 1, "CP-2 NPSH"),
        # --- hotwell makeup and spill --------------------------------------
        # Both valves pass 79 klb/hr (10 kg/s) wide open at the design point.
        "makeup_flow": _affine("KLB/HR", *_KLBH, 0, 100, 0, "MAKEUP FLOW"),
        "spill_flow": _affine("KLB/HR", *_KLBH, 0, 100, 0, "SPILL FLOW"),
        "makeup_valve_pos": _affine("PERCENT", *_PCT, 0, 100, 0, "MAKEUP VLV"),
        "spill_valve_pos": _affine("PERCENT", *_PCT, 0, 100, 0, "SPILL VLV"),
        # --- optional solar field and battery ------------------------------
        "sunlight": _affine("W/M2", 1.0, 0.0, 0, 1200, 0, "SUNLIGHT"),
        "solar_power": _affine("MW", *_MW, 0, 30, 1, "SOLAR OUTPUT"),
        "bus_load": _affine("MW", *_MW, 0, 80, 1, "BUS LOAD"),
        # Zero at the top of the dial: right is discharging, left is charging.
        "battery_power": _affine("MW", *_MW, -25, 25, 1, "BATT POWER"),
        "battery_charge": _affine("PERCENT", *_PCT, 0, 100, 0, "BATT CHARGE"),
    }
    # --- derived indications (no sensed instrument of their own) ------------
    t["shaft_rpm"] = _affine("RPM", 120.0 / POLES, 0.0, 3000, 4200, 0,
                             "SHAFT SPEED", source="frequency")
    return t


def units_for(instruments: set[str]) -> dict[str, dict[str, Any]]:
    """The entries a plant with these instruments can show, derived ones included."""
    return {k: d for k, d in display_table().items() if d.get("source", k) in instruments}


def convert(name: str, si_value: float,
            table: dict[str, dict[str, Any]] | None = None) -> float:
    """Apply the table's affine conversion — the same arithmetic the client does."""
    d = (table or display_table())[name]
    return si_value * d["scale"] + d["offset"]


def format_value(name: str, si_value: float,
                 table: dict[str, dict[str, Any]] | None = None) -> str:
    """Conversion plus per-instrument resolution, for server-rendered text."""
    tbl = table or display_table()
    d = tbl[name]
    return f"{convert(name, si_value, tbl):.{d['decimals']}f} {d['unit']}"
