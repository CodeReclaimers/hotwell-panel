"""What one plant configuration offers the board.

Since hotwell 0.5.0 the instruments, actions and alarm conditions depend on
which optional equipment is switched on. Everything that used to read
OBSERVATION_SPEC, ACTION_SCHEMA or the protection table directly asks for a
`Contract` instead.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache

from hotwell.actions import ACTION_SCHEMA, OPTIONAL_ACTIONS, ActionSpec
from hotwell.protection.tables import ProtectionTable, load_protection_table
from hotwell.sensors import OBSERVATION_SPEC, OPTIONAL_INSTRUMENTS, InstrumentSpec

#: Every set of optional sections a plant can have: the battery needs the solar
#: field (hotwell refuses it alone). `economizer` is optional too, but has no
#: instrument, action or alarm, so it makes no difference here.
PLANTS: tuple[frozenset[str], ...] = (
    frozenset(), frozenset({"solar"}), frozenset({"solar", "battery"}))


@dataclass(frozen=True)
class Contract:
    options: frozenset[str]
    instruments: tuple[InstrumentSpec, ...]
    actions: tuple[ActionSpec, ...]
    table: ProtectionTable

    @property
    def instrument_names(self) -> set[str]:
        return {s.name for s in self.instruments}

    @property
    def action_keys(self) -> set[str]:
        return {a.key for a in self.actions}

    @property
    def digest(self) -> str:
        """Lets a cached page, or a golden file, notice that the list moved."""
        payload = json.dumps([[s.name, s.units, s.lo, s.hi, s.resolution]
                              for s in self.instruments], sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


@cache
def contract(options: frozenset[str] = frozenset()) -> Contract:
    """The contract of a plant with these optional sections switched on."""
    instruments, actions = OBSERVATION_SPEC, ACTION_SCHEMA
    for section, specs in OPTIONAL_INSTRUMENTS.items():
        instruments += specs if section in options else ()
    for section, specs in OPTIONAL_ACTIONS.items():
        actions += specs if section in options else ()
    return Contract(options, instruments, actions,
                    load_protection_table(options=options))
