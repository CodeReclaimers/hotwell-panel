"""§12.3 — manifest validation, including the full-coverage check.

Because this runs against the *installed* `hotwell`'s live contracts, it is
also the cross-repo compatibility gate: a core release that renames an
instrument, drops an action or adds a protection condition fails here first.
"""
from __future__ import annotations

import pytest
import yaml

from hotwell_panel import manifest as M
from hotwell_panel.contracts import PLANTS, contract

FULL = contract(PLANTS[-1])          # solar field and battery


@pytest.fixture(scope="module")
def m():
    return M.load()


def test_shipped_manifest_is_valid(m):
    problems = M.validate(m)
    for p in problems:
        print("  -", p)
    assert problems == []
    for p in m.panels:
        n = "all" if p.windows is None else len(p.windows)
        print(f"  {p.id:<8} {len(p.elements):3d} devices, {n} windows")


@pytest.mark.parametrize("options", PLANTS, ids=lambda o: "+".join(sorted(o)) or "base")
def test_every_contract_name_is_on_the_board(m, options):
    """§6.1 coverage, computed here independently of the validator."""
    c = contract(options)
    plant = m.for_plant(c)
    placed = {n for _, e in plant.placed() for n in e.instruments()}
    actions = {k for _, e in plant.placed() for k in e.actions()}
    print(f"\n  {len(c.instrument_names & placed)}/{len(c.instrument_names)} instruments, "
          f"{len(c.action_keys & actions)}/{len(c.action_keys)} actions on "
          f"{len(plant.panels)} panels")
    assert c.instrument_names <= placed
    assert c.action_keys == actions
    assert placed - M.DERIVED == c.instrument_names, "nothing the plant does not have"


@pytest.mark.parametrize("options", PLANTS, ids=lambda o: "+".join(sorted(o)) or "base")
def test_every_alarm_window_is_on_exactly_one_operating_panel(m, options):
    """The tab alarms depend on it: no owner = an alarm nobody is told about."""
    c = contract(options)
    owners = {}
    for p in m.for_plant(c).panels:
        for w in p.windows or ():
            owners.setdefault(w, []).append(p.id)
    print(f"\n  {owners}")
    assert owners.keys() == {w.id for w in c.table.conditions}
    assert all(len(v) == 1 for v in owners.values())


def test_trip_labels_are_the_ones_hotwell_records():
    """`external_trip_labels` is a hand list; hold it to the installed source."""
    import inspect
    import re

    from hotwell.simulator import Simulator
    src = inspect.getsource(Simulator)
    # Upper-case string literals that look like trip labels, f-string heads included.
    found = set(re.findall(r'"([A-Z][A-Z_]+)(?::[^"]*)?"', src))
    found = {f for f in found if f.endswith("_TRIP") or f.endswith("MFT")}
    calls = src.count("record_external_trip(")
    known = M.external_trip_labels(frozenset({"solar", "battery"}))
    print(f"\n  {calls} record_external_trip calls; labels in source {sorted(found)}")
    assert calls == 5, "hotwell records trips somewhere new: check external_trip_labels"
    assert found <= known, sorted(found - known)
    assert {"MANUAL_MFT", "MANUAL_TURBINE_TRIP", "BATTERY_TRIP", "MFT"} <= known


def test_panels_follow_the_plant(m):
    """No solar panel without a solar field; no battery devices without one."""
    ids = {o: [p.id for p in m.for_plant(contract(o)).panels] for o in PLANTS}
    print(f"\n  {[(sorted(o), i) for o, i in ids.items()]}")
    assert "solar" not in ids[PLANTS[0]]
    assert ids[PLANTS[1]] == ids[PLANTS[2]] == [*ids[PLANTS[0]], "solar"]
    solar_only = {e.id for _, e in m.for_plant(contract(PLANTS[1])).placed()}
    assert "station_solar" in solar_only and "station_battery" not in solar_only


def test_every_pump_has_a_grip(m):
    grips = [e.options.get("pump") for _, e in m.placed() if e.kind == "grip"]
    assert sorted(grips) == ["cp1", "cp2", "fp1", "fp2"], grips


def test_one_controller_station_per_loop(m):
    """Every loop hotwell has, the governor, the solar limit and the battery."""
    loops = [e.options.get("loop") for _, e in m.placed() if e.kind == "station"]
    assert sorted(loops) == ["battery", "da_level", "drum_level", "drum_pressure",
                             "governor", "hotwell_level", "hotwell_spill", "solar"]
    lvl = next(e for _, e in m.placed() if e.id == "station_drum_level")
    assert lvl.options["element_mode_lamp"] is True, \
        "§6.3: drum-level station shows the 1E/3E element mode"


# ----------------------------------------------------- validator behaviour


def _write(tmp_path, mutate):
    raw = yaml.safe_load((M.DEFAULT_PATH).read_text())
    mutate(raw)
    p = tmp_path / "m.yaml"
    p.write_text(yaml.safe_dump(raw))
    return p


def _by_id(raw, eid):
    """Target elements by id: index-based fixtures broke the moment the
    annunciator control buttons were prepended to the list."""
    return next(e for p in raw["panels"] for e in p["elements"] if e["id"] == eid)


def _drop_instrument(raw, name):
    for p in raw["panels"]:
        p["elements"] = [e for e in p["elements"] if e.get("instrument") != name]
        for e in p["elements"]:
            pens = (e.get("options") or {}).get("pens")
            if pens:
                e["options"]["pens"] = [n for n in pens if n != name]


def _panel(raw, pid):
    return next(p for p in raw["panels"] if p["id"] == pid)


def test_unknown_instrument_is_caught(tmp_path):
    def mutate(raw):
        _by_id(raw, "gauge_hotwell_level")["instrument"] = "not_an_instrument"
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("not_an_instrument" in p for p in problems), problems


def test_unknown_action_is_caught(tmp_path):
    def mutate(raw):
        _by_id(raw, "grip_cp1")["options"]["start_action"] = "cp1.launch"
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("cp1.launch" in p for p in problems), problems


def test_dropping_an_instrument_fails_coverage(tmp_path):
    """The check that would catch a gauge quietly disappearing."""
    def mutate(raw):
        _drop_instrument(raw, "hotwell_level")
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("hotwell_level" in p and "unplaced" in p for p in problems), \
        problems


def test_unplaced_without_a_reason_is_caught(tmp_path):
    def mutate(raw):
        _drop_instrument(raw, "hotwell_level")
        raw["unplaced"] = {"hotwell_level": "  "}
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("hotwell_level" in p and "with a reason" in p for p in problems), problems


def test_placed_and_unplaced_is_contradictory(tmp_path):
    def mutate(raw):
        raw["unplaced"] = {"hotwell_level": "shown elsewhere"}
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("both placed and listed" in p for p in problems), problems


def test_overlap_is_caught(tmp_path):
    def mutate(raw):
        over = _by_id(raw, "gauge_hotwell_level")
        _by_id(raw, "gauge_condensate_flow").update(x=over["x"], y=over["y"])
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("overlaps" in p for p in problems), problems


def test_off_canvas_is_caught(tmp_path):
    def mutate(raw):
        _by_id(raw, "gauge_hotwell_level")["x"] = 1592
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("outside canvas" in p for p in problems), problems


def test_off_grid_is_caught(tmp_path):
    def mutate(raw):
        _by_id(raw, "gauge_hotwell_level")["y"] = 249    # §10: 8 px grid
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("off the 8 px grid" in p for p in problems), problems


def test_shrinking_the_annunciator_grid_is_caught(tmp_path):
    def mutate(raw):
        _panel(raw, "feed")["annunciator"]["rows"] = 2     # 8 cells, 8 windows
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("annunciator grid" in p for p in problems), problems


def test_an_unassigned_window_is_caught(tmp_path):
    """The failure that would hide an alarm: a new condition on no panel."""
    def mutate(raw):
        _panel(raw, "feed")["windows"].remove("CP1_SUCTION")
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert problems == ["window CP1_SUCTION: on no operating panel"], problems


def test_a_window_on_two_operating_panels_is_caught(tmp_path):
    def mutate(raw):
        _panel(raw, "boiler")["windows"].append("DA_LO")
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert problems == ["window DA_LO: on 2 operating panels"], problems


def test_an_unassigned_trip_label_is_caught(tmp_path):
    def mutate(raw):
        _panel(raw, "solar")["trips"].remove("BATTERY_TRIP")
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert problems == ["trip label BATTERY_TRIP: on no operating panel"], problems


def test_equipment_only_devices_must_say_so(tmp_path):
    """A battery gauge without `requires` would be blank on a plant without one."""
    def mutate(raw):
        del _by_id(raw, "unit_battery_charge")["requires"]
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert problems == ["unit_battery_charge: this plant has no instrument "
                        "'battery_charge'"], problems


def test_same_id_for_different_devices_is_caught(tmp_path):
    def mutate(raw):
        _by_id(raw, "boiler_feed_flow")["id"] = "gauge_feed_flow"
    problems = M.validate(M.load(_write(tmp_path, mutate)))
    assert any("two different devices" in p for p in problems), problems


def test_load_validated_raises_with_every_problem(tmp_path):
    """Startup reports all faults at once, not just the first."""
    def mutate(raw):
        _by_id(raw, "gauge_hotwell_level")["instrument"] = "nope"
        _by_id(raw, "gauge_condensate_flow")["y"] = 249
    with pytest.raises(M.ManifestError) as exc:
        M.load_validated(_write(tmp_path, mutate))
    msg = str(exc.value)
    print(f"\n  {msg}")
    assert "2 manifest problem(s)" in msg
    assert "no instrument 'nope'" in msg
    assert "off the 8 px grid" in msg


def test_a_broken_manifest_fails_server_startup(tmp_path):
    """§12.3's real claim: the gate is wired, not merely available.

    `create_app` -> `PanelAssets` -> `load_validated`, so a contract
    mismatch must stop the server rather than producing a subtly wrong board.
    """
    from hotwell_panel.server import create_app
    from hotwell_panel.session import SimSession

    def mutate(raw):
        _by_id(raw, "gauge_drum_level")["instrument"] = "gone_from_the_core"
    bad = _write(tmp_path, mutate)
    with pytest.raises(M.ManifestError, match="gone_from_the_core"):
        create_app(SimSession(sessions_dir=tmp_path), manifest_path=bad)
