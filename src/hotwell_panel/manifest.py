"""Board placement manifest: loading and validation against live contracts (§6.1).

The board is several panels, one per operating position. The manifest places
every device on a panel, and every alarm window on exactly one operating panel.

It is validated against the *installed* `hotwell` for every plant the instructor
can set up, so a core release that moves a contract fails here first. The
coverage rules are the important ones. Each of these is on the board, or listed
as left off with a reason:

* every instrument,
* every operator action,
* every alarm window (on one operating panel),
* every trip label that has no window,
* every gauge glass.

A silently missing control is otherwise indistinguishable from a deliberate
omission.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from hotwell.local import LOCAL_SPEC
from hotwell.plant import PUMP_NAMES

from hotwell_panel.contracts import PLANTS, Contract, contract

KINDS = {"gauge", "lamp", "grip", "station", "breaker", "chart", "button", "glass"}

#: §7: room for every window of a panel plus ~30% engraved blank spares.
SPARE_FRACTION = 0.30

#: Instrument and action references may appear under these option keys as well
#: as the element's own `instrument` field.
INSTRUMENT_OPTION_KEYS = ("output_instrument", "extra_instruments", "pens")
ACTION_OPTION_KEYS = ("mode_action", "manual_action", "start_action",
                      "stop_action", "action", "raise_action", "lower_action",
                      "target_action", "power_action", "limit_action")

#: Derived in displayunits, not sensed: a legitimate gauge without an instrument.
DERIVED = {"shaft_rpm"}

GRID = 8  # §10: align everything to an 8 px grid.

#: A gauge's footprint is bigger than its dial: the bezel rings it and an
#: engraved label plate sits underneath.
GAUGE_BEZEL = 3
GAUGE_PLATE_H = 17


def external_trip_labels(options: frozenset[str]) -> set[str]:
    """First-out labels hotwell records that are not alarm ids, up to the ':'
    (every `record_external_trip` call in its simulator)."""
    labels = {f"{p.upper()}_TRIP" for p in PUMP_NAMES}
    labels |= {"MFT", "MANUAL_MFT", "MANUAL_TURBINE_TRIP"}
    return labels | ({"BATTERY_TRIP"} if "battery" in options else set())


class ManifestError(ValueError):
    """Manifest does not match the installed contracts, or is malformed."""


@dataclass
class Element:
    id: str
    kind: str
    x: int
    y: int
    instrument: str | None = None
    size: int | None = None
    w: int | None = None
    h: int | None = None
    label: str | None = None
    requires: str | None = None      # optional equipment this device belongs to
    options: dict[str, Any] = field(default_factory=dict)

    def _refs(self, keys: tuple[str, ...]) -> list[str]:
        out: list[str] = []
        for key in keys:
            v = self.options.get(key)
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, list):
                out += [s for s in v if isinstance(s, str)]
        return out

    def instruments(self) -> list[str]:
        own = [self.instrument] if self.instrument else []
        return own + self._refs(INSTRUMENT_OPTION_KEYS)

    def actions(self) -> list[str]:
        return self._refs(ACTION_OPTION_KEYS)

    def box(self) -> tuple[int, int, int, int]:
        """Everything the device covers, plates included."""
        if self.kind == "gauge" and self.size:
            return (self.x - GAUGE_BEZEL, self.y - GAUGE_BEZEL,
                    self.x + self.size + GAUGE_BEZEL,
                    self.y + self.size + GAUGE_BEZEL + GAUGE_PLATE_H)
        return (self.x, self.y, self.x + (self.w or self.size or 0),
                self.y + (self.h or self.size or 0))


@dataclass
class Panel:
    """One operating position."""

    id: str
    title: str
    annunciator: dict[str, int]
    elements: list[Element]
    requires: str | None = None
    #: alarm ids shown here; None = every window (the unit overview repeats all)
    windows: list[str] | None = None
    #: first-out labels without a window that this panel answers for
    trips: list[str] = field(default_factory=list)
    regions: dict[str, dict[str, int]] = field(default_factory=dict)
    groups: list[dict[str, Any]] = field(default_factory=list)
    mimic: str | None = None


@dataclass
class Manifest:
    version: int
    canvas: dict[str, int]
    panels: list[Panel]
    unplaced: dict[str, str]

    def placed(self) -> Iterator[tuple[Panel, Element]]:
        for p in self.panels:
            for e in p.elements:
                yield p, e

    def for_plant(self, c: Contract) -> Manifest:
        """This manifest with only what the plant's optional equipment allows."""
        def on(item) -> bool:
            req = item.get("requires") if isinstance(item, dict) else item.requires
            return req is None or req in c.options

        ids = {w.id for w in c.table.conditions}
        optional = {w.id for w in contract(PLANTS[-1]).table.conditions} - ids
        panels = [Panel(
            id=p.id, title=p.title, annunciator=p.annunciator,
            elements=[e for e in p.elements if on(e)], requires=p.requires,
            windows=(None if p.windows is None
                     else [w for w in p.windows if w not in optional]),
            trips=p.trips, regions=p.regions,
            groups=[g for g in p.groups if on(g)], mimic=p.mimic)
            for p in self.panels if on(p)]
        return Manifest(self.version, self.canvas, panels, self.unplaced)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form for the `hello` message."""
        return {
            "version": self.version, "canvas": self.canvas,
            "unplaced": self.unplaced,
            "panels": [{
                "id": p.id, "title": p.title, "annunciator": p.annunciator,
                "windows": p.windows, "trips": p.trips, "regions": p.regions,
                "groups": p.groups, "mimic": p.mimic,
                "elements": [{
                    "id": e.id, "kind": e.kind, "x": e.x, "y": e.y,
                    "instrument": e.instrument, "size": e.size,
                    "w": e.w, "h": e.h, "label": e.label, "options": e.options,
                } for e in p.elements],
            } for p in self.panels],
        }


DEFAULT_PATH = Path(__file__).parent / "panel_manifest.yaml"


def _parse(cls, row: dict[str, Any], **given):
    unknown = set(row) - set(cls.__dataclass_fields__)
    if unknown:
        raise ManifestError(f"{row.get('id')}: unknown keys {sorted(unknown)}")
    return cls(**{**row, **given})


def load(path: str | Path | None = None) -> Manifest:
    """Parse the manifest (structure only — see `validate` for the contracts)."""
    raw = yaml.safe_load(Path(path or DEFAULT_PATH).read_text())
    common = raw.get("common") or {}

    def elements(rows: list[dict]) -> list[Element]:
        return [_parse(Element, e, options=e.get("options") or {}) for e in rows]

    panels = [_parse(
        Panel, p,
        elements=elements(p["elements"]) + elements(common.get("elements") or []),
        regions={**(common.get("regions") or {}), **(p.get("regions") or {})})
        for p in raw["panels"]]
    return Manifest(version=int(raw["version"]), canvas=raw["canvas"],
                    panels=panels, unplaced=raw.get("unplaced") or {})


def validate(m: Manifest) -> list[str]:
    """Every problem, for every plant the instructor can set up. Empty = valid.

    Returning rather than raising reports all faults at once, not the first.
    """
    problems: list[str] = []
    for options in PLANTS:
        c = contract(options)
        for p in _validate_plant(m.for_plant(c), c):
            if p not in problems:
                problems.append(p)
    return problems


def _validate_plant(m: Manifest, c: Contract) -> list[str]:
    problems = [f"duplicate id: {i}" for ids in (
        [p.id for p in m.panels], *([e.id for e in p.elements] for p in m.panels))
        for i, n in Counter(ids).items() if n > 1]
    seen: dict[str, Element] = {}
    for _, e in m.placed():          # the common devices are on every panel
        if seen.setdefault(e.id, e) != e:
            problems.append(f"duplicate id: {e.id} is two different devices")
    glasses = {s.name for s in LOCAL_SPEC}
    for _, e in m.placed():
        if e.kind not in KINDS:
            problems.append(f"{e.id}: unknown kind {e.kind!r} (want {sorted(KINDS)})")
        if e.x % GRID or e.y % GRID:
            problems.append(f"{e.id}: ({e.x},{e.y}) is off the {GRID} px grid")
        problems += [f"{e.id}: this plant has no instrument {n!r}"
                     for n in e.instruments() if n not in c.instrument_names | DERIVED]
        problems += [f"{e.id}: this plant has no action {k!r}"
                     for k in e.actions() if k not in c.action_keys]
        if e.kind == "glass" and e.options.get("indicator") not in glasses:
            problems.append(f"{e.id}: no gauge glass {e.options.get('indicator')!r}")
    problems += _check_coverage(m, c, glasses)
    problems += _check_windows(m, c)
    for p in m.panels:
        problems += _check_geometry(p, m.canvas)
    return problems


def _check_coverage(m: Manifest, c: Contract, glasses: set[str]) -> list[str]:
    problems = []
    placed = {n for _, e in m.placed() for n in e.instruments()}
    placed |= {k for _, e in m.placed() for k in e.actions()}
    placed |= {e.options.get("indicator") for _, e in m.placed() if e.kind == "glass"}
    wanted = c.instrument_names | c.action_keys | glasses
    for name in sorted(wanted):
        if name in placed and name in m.unplaced:
            problems.append(f"{name}: both placed and listed under unplaced:")
        elif name not in placed and not str(m.unplaced.get(name, "")).strip():
            problems.append(f"{name}: neither placed nor listed under unplaced: "
                            f"with a reason")
    full = contract(PLANTS[-1])
    known = full.instrument_names | full.action_keys | glasses
    problems += [f"unplaced: {n!r} is not in the contract"
                 for n in sorted(m.unplaced) if n not in known]
    return problems


def _check_windows(m: Manifest, c: Contract) -> list[str]:
    """Each window and each window-less trip belongs to one operating panel, so
    its alarm shows on exactly one selector tab."""
    problems = []
    ids = {w.id for w in c.table.conditions}
    for what, want, have in (
            ("window", ids, [w for p in m.panels for w in p.windows or ()]),
            ("trip label", external_trip_labels(c.options),
             [t for p in m.panels for t in p.trips])):
        count = Counter(have)
        problems += [f"{what} {i}: on no operating panel" for i in sorted(want - set(have))]
        problems += [f"{what} {i}: on {n} operating panels"
                     for i, n in sorted(count.items()) if n > 1]
        if what == "window":
            problems += [f"window {i}: not in the protection table"
                         for i in sorted(set(have) - want)]
    for p in m.panels:
        needed = len(ids) if p.windows is None else len(p.windows)
        cells = int(p.annunciator["cols"]) * int(p.annunciator["rows"])
        want_cells = math.ceil(needed * (1.0 + SPARE_FRACTION))
        if cells < want_cells:
            problems.append(f"{p.id}: annunciator grid holds {cells} windows; needs "
                            f">= {want_cells} ({needed} + {int(SPARE_FRACTION * 100)}% spares)")
    return problems


def _check_geometry(p: Panel, canvas: dict[str, int]) -> list[str]:
    """Nothing off the canvas, nothing on top of anything else: a drawing mistake
    is a startup failure, not something to spot in a screenshot."""
    problems = []
    cw, ch = int(canvas["width"]), int(canvas["height"])
    a = p.annunciator
    boxes = [(e.id, e.box()) for e in p.elements]
    boxes += [(f"{p.id}.{name}", (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]))
              for name, r in p.regions.items()]
    boxes.append((f"{p.id}.annunciator", (
        a["x"], a["y"], a["x"] + a["cols"] * a["cell_w"], a["y"] + a["rows"] * a["cell_h"])))
    for i, (id_a, ba) in enumerate(boxes):
        if ba[0] < 0 or ba[1] < 0 or ba[2] > cw or ba[3] > ch:
            problems.append(f"{id_a}: {ba} outside canvas {cw}x{ch}")
        for id_b, bb in boxes[i + 1:]:
            if ba[0] < bb[2] and bb[0] < ba[2] and ba[1] < bb[3] and bb[1] < ba[3]:
                ox = min(ba[2], bb[2]) - max(ba[0], bb[0])
                oy = min(ba[3], bb[3]) - max(ba[1], bb[1])
                problems.append(f"{id_a} overlaps {id_b} by {ox}x{oy} px")
    return problems


def load_validated(path: str | Path | None = None) -> Manifest:
    """Load and validate; raises with every problem listed (server startup)."""
    m = load(path)
    problems = validate(m)
    if problems:
        raise ManifestError(
            f"{len(problems)} manifest problem(s):\n  " + "\n  ".join(problems))
    return m
