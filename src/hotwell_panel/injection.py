"""The instructor's live events: what can be inserted, and whether it is valid.

`describe` is the single list behind the instructor form: the client draws one
control per parameter and knows nothing about the events. It is built from
hotwell's own tables, so a fault type added there shows up here, and
`test_injection.py` fails until it has a description.

`resolve` turns the form's values into a hotwell scenario event and checks it.
Checking matters: hotwell validates events when a scenario *file* is loaded, and
an injected event never passes through there. A bad one would raise inside a
simulator step and stop the real-time loop.
"""
from __future__ import annotations

import math
from typing import Any

import yaml
from hotwell.faults import FACTOR_FAULTS, OPTIONAL_FAULTS, STUCK_TARGETS
from hotwell.plant import PUMP_NAMES
from hotwell.scenario import EVENT_TYPES, load_scenario
from hotwell.sensors import SENSOR_FAULT_KINDS
from hotwell.simulator import Simulator

#: event type -> (menu text, default of its factor)
_FACTORS: dict[str, tuple[str, float]] = {
    "pump_degrade": ("PUMP WEAR (head x factor)", 0.9),
    "valve_degrade": ("VALVE RESTRICTED (flow x factor)", 0.7),
    "actuator_slow": ("ACTUATOR SLOW (speed x factor)", 0.2),
    "firing_degrade": ("POOR COMBUSTION (efficiency x factor)", 0.9),
    "condenser_fouling": ("CONDENSER FOULING (load pressure rise x factor)", 2.0),
    "tube_leak": ("BOILER TUBE LEAK", 2.0),
    "solar_degrade": ("PART OF SOLAR FIELD LOST (output x factor)", 0.7),
    "battery_power_loss": ("BATTERY POWER REDUCED (power x factor)", 0.5),
    "battery_capacity_loss": ("BATTERY CAPACITY REDUCED (energy x factor)", 0.7),
}

#: sensor-fault parameter -> (default, unit); {unit} is the instrument's own
_SENSOR_PARAMS: dict[str, tuple[float, str]] = {
    "bias": (-0.1, "{unit}"), "rate": (0.001, "{unit}/s"),
    "tau_s": (30.0, "s"), "factor": (5.0, "x"),
}


class InjectionError(ValueError):
    """The event cannot be applied to this plant; the text says why."""


def _choice(name: str, choices, default: str | None = None, **kw) -> dict[str, Any]:
    choices = list(choices)
    return {"name": name, "kind": "choice", "choices": choices,
            "default": default or choices[0], "unit": "", **kw}


def _number(name: str, default: float, unit: str = "", **kw) -> dict[str, Any]:
    return {"name": name, "kind": "number", "choices": [], "default": default,
            "unit": unit, **kw}


_RAMP = _number("ramp_s", 0.0, "s")
_DURATION = _number("duration_s", 0.0, "s (0 = stays)")


def describe(sim: Simulator) -> list[dict[str, Any]]:
    """Every event this plant accepts, as forms. `when` = shown only if another
    parameter has that value."""
    daily = bool(sim.scenario and sim.scenario.daily_load)
    forms: list[tuple[str, str, list[dict]]] = [
        ("trip_pump", "TRIP PUMP", [_choice("target", PUMP_NAMES)]),
        ("inhibit_start", "INHIBIT PUMP START", [_choice("target", PUMP_NAMES, "cp2")]),
        ("sensor_fault", "INSTRUMENT FAULT",
         [_choice("target", sim.sensors.names, "drum_level"),
          _choice("kind", SENSOR_FAULT_KINDS, "bias")]
         + [_number(p, *_SENSOR_PARAMS[p], when={"kind": kind})
            for kind, params in SENSOR_FAULT_KINDS.items() for p in params]
         + [_DURATION]),
        ("actuator_stuck", "ACTUATOR STUCK",
         [_choice("target", STUCK_TARGETS), _DURATION]),
        # The non-vital block follows the scenario's daily load when it has one,
        # and hotwell refuses to combine the two.
        ("set_load", "LOAD CHANGE",
         [_choice("target", ["vital"] if daily else ["nonvital", "vital"]),
          _number("delta_mw", 6.0, "MW"), _RAMP]),
        ("set_air_ingress", "CONDENSER AIR LEAK",
         [_number("value", 2000.0, "Pa added")]),
    ]
    for etype, (_attr, targets, pname) in FACTOR_FAULTS.items():
        label, default = _FACTORS[etype]
        params = [_choice("target", targets)] if targets else []
        unit = "kg/s" if etype == "tube_leak" else "x"
        forms.append((etype, label, params + [_number(pname, default, unit), _RAMP]))
    forms += [
        ("cloud", "CLOUD OVER THE FIELD",
         [_number("depth", 0.8, "of the light"), _number("ramp_s", 60.0, "s"),
          _number("duration_s", 600.0, "s")]),
        ("trip_battery", "TRIP BATTERY", []),
    ]
    return [{"event": e, "label": label, "params": params}
            for e, label, params in forms
            if OPTIONAL_FAULTS.get(e) is None or OPTIONAL_FAULTS[e] in sim.options]


class _Text:
    """A YAML text hotwell's scenario loader accepts in place of a file."""

    def __init__(self, text: str) -> None:
        self._text = text

    def read_text(self) -> str:
        return self._text


def resolve(sim: Simulator, etype: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Form values -> hotwell event parameters, validated for this plant."""
    if etype == "action" or etype not in EVENT_TYPES:
        raise InjectionError(f"{etype!r} is not an event that can be inserted")
    section = OPTIONAL_FAULTS.get(etype)
    if section is not None and section not in sim.options:
        raise InjectionError(f"{etype}: this plant has no {section}")
    p = dict(raw)
    for name, value in p.items():
        if isinstance(value, float) and not math.isfinite(value):
            raise InjectionError(f"{etype}: {name} must be a finite number")
    try:
        if etype in ("trip_pump", "inhibit_start") and p.get("target") not in PUMP_NAMES:
            raise InjectionError(f"{etype}: no pump {p.get('target')!r}")
        if etype == "trip_pump" or etype == "trip_battery":
            p["reason"] = str(p.get("reason") or "instructor")
        if etype == "set_air_ingress":
            p = {"value": float(p["value"])}
        if etype == "set_load":
            p = _set_load(sim, p)
        if etype == "sensor_fault" and p.get("target") not in sim.sensors.spec:
            raise InjectionError(f"this plant has no instrument {p.get('target')!r}")
        if etype in ("sensor_fault", "actuator_stuck"):
            duration = float(p.pop("duration_s", 0.0))
            if duration > 0.0:
                p["t_end"] = sim.t + duration
        # hotwell's own validation of a scenario file, on a one-event scenario.
        load_scenario(_Text(yaml.safe_dump({
            "name": "injected", "init": {"load_mw": 60.0}, "end": {"max_t": 1.0},
            "events": [{"t": 0.0, "type": etype, **p}]})))
    except InjectionError:
        raise
    except KeyError as exc:
        raise InjectionError(f"{etype}: missing {exc}") from exc
    except (TypeError, ValueError, yaml.YAMLError) as exc:
        raise InjectionError(str(exc).removeprefix("injected: ")) from exc
    return p


def _set_load(sim: Simulator, p: dict[str, Any]) -> dict[str, Any]:
    """{target, delta_mw | p0_mw | p0} -> {target, p0 [W], ramp_s}.

    The form offers a change in MW; hotwell takes an absolute power in watts.
    """
    target = p.get("target", "nonvital")
    if target not in ("vital", "nonvital"):
        raise InjectionError(f"set_load: no load block {target!r}")
    if target == "nonvital" and sim.scenario and sim.scenario.daily_load:
        raise InjectionError("set_load: the non-vital load follows this "
                             "scenario's daily load curve")
    if "p0" in p:
        p0 = float(p["p0"])
    elif "p0_mw" in p:
        p0 = float(p["p0_mw"]) * 1e6
    else:
        p0 = getattr(sim.plant.loads, target).p0 + float(p.get("delta_mw", 0.0)) * 1e6
    out = {"target": target, "p0": max(0.0, p0)}
    if float(p.get("ramp_s", 0.0)) != 0.0:
        out["ramp_s"] = float(p["ramp_s"])
    return out
