"""The operating panels in a browser: switching, and seeing an alarm on a panel that
is not in view. Fixture `open_board` is in conftest.py."""
from __future__ import annotations

import time

import pytest

ALL = {"solar": True, "battery": True, "economizer": True}
TAB = """id => { const t = document.querySelector(`[data-panel="${id}"]`);
  return {level: [...t.classList].find(c => c.startsWith('level-')).slice(6),
          trip: t.classList.contains('trip'), count: t.querySelector('.tab-count')?.textContent,
          headline: t.querySelector('.tab-headline')?.textContent}; }"""


def tab(page, panel):
    return page.evaluate(TAB, panel)


def wait_level(page, panel, level):
    page.wait_for_function(
        "([id, l]) => document.querySelector(`[data-panel=\"${id}\"]`)"
        ".classList.contains(`level-${l}`)", arg=[panel, level], timeout=15000)


def shown(page):
    return page.get_attribute(".panel-tab.selected", "data-panel")


def run(page, speed=1):
    page.evaluate(f"panel.conn.instructor('speed', {{speed: {speed}}})")
    page.evaluate("panel.conn.instructor('run')")


def inject(page, event, **params):
    page.evaluate("([event, params]) => panel.conn.instructor('inject_event', {event, params})",
                  [event, params])


# ----------------------------------------------------------------- switching


def test_keys_clicks_and_the_address_select_a_panel(open_board):
    new_page, _ = open_board("builtin:load_step", ALL)
    page = new_page()
    assert shown(page) == "unit"
    ids = page.evaluate("panel.store.hello.manifest.panels.map(p => p.id)")
    for i, pid in enumerate(ids):
        page.keyboard.press(str(i + 1))
        page.wait_for_function("id => location.hash === '#' + id", arg=pid)
        assert shown(page) == pid
    page.click('[data-panel="boiler"]')
    assert shown(page) == "boiler"
    assert page.locator('[data-element="station_drum_level"]').count() == 1
    page.reload()
    page.wait_for_function("window.panel && window.panel.store.frame !== null")
    assert shown(page) == "boiler", "a reload stays on the panel"
    assert shown(new_page("turbine")) == "turbine", "a second operator's window"


def test_a_second_window_sets_the_speed_for_both(open_board):
    new_page, session = open_board("builtin:load_step")
    first, second = new_page(), new_page("boiler")
    first.click(".ins-toggle")
    second.click(".ins-toggle")
    run(first)
    first.select_option("#ins-speed", "20")
    second.wait_for_function("document.querySelector('#ins-speed').value === '20'")
    assert session.speed == 20


def test_digits_typed_in_a_form_do_not_switch(open_board):
    new_page, _ = open_board("builtin:load_step")
    page = new_page("boiler")
    page.click(".ins-toggle")
    page.fill("#ins-hour", "")
    page.type("#ins-hour", "4")
    assert shown(page) == "boiler" and page.input_value("#ins-hour") == "4"


def test_switching_is_quick(open_board):
    """Key press to the new panel painted, with the sim running."""
    new_page, _ = open_board("builtin:load_step", ALL)
    page = new_page()
    run(page)
    ms = page.evaluate("""async () => {
        const out = [];
        for (const key of ['2', '3', '4', '5', '1', '3', '2', '4']) {
          const t0 = performance.now();
          window.dispatchEvent(new KeyboardEvent('keydown', {key}));
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          out.push(Math.round(performance.now() - t0));
        }
        return out; }""")
    print(f"\n  key press to paint [ms]: {ms}")
    assert sorted(ms)[len(ms) // 2] < 200


@pytest.mark.parametrize("fidelity", [None, {"solar": True}, ALL], ids=["base", "solar", "all"])
def test_every_panel_draws_everything_on_it(open_board, fidelity):
    """No device falls through to the placeholder, no gauge without a face or a
    reading, no plate text wider than its plate."""
    new_page, session = open_board("builtin:load_step", fidelity)
    page = new_page()
    for p in page.evaluate("panel.store.hello.manifest.panels"):
        page.click(f'[data-panel="{p["id"]}"]')
        page.wait_for_timeout(150)
        got = page.evaluate("""() => ({
            devices: document.querySelectorAll('#layer-elements > g').length,
            placeholders: document.querySelectorAll('.placeholder').length,
            faceless: [...document.querySelectorAll('.gauge')]
              .filter(g => !g.querySelector('[id^="face-"]')).length,
            blank: [...document.querySelectorAll('.gauge-digital')]
              .filter(t => t.textContent === '—').length,
            wide: [...document.querySelectorAll('.plate, #layer-groups')].flatMap(g =>
              [...g.querySelectorAll('text')].filter(t => t.getBBox().width >
                t.previousElementSibling.getBBox().width).map(t => t.textContent)),
            mimic: document.querySelectorAll('#layer-mimic .vessel').length})""")
        print(f"  {p['id']:<8} {got}")
        assert got["devices"] == len(p["elements"])
        assert (got["placeholders"], got["faceless"], got["blank"]) == (0, 0, 0)
        assert got["wide"] == [] and got["mimic"] > 0


def test_nothing_covers_the_status_bar(open_board):
    """Refusals and the running procedure are reported there. It used to lie
    under the collapsed instructor drawer."""
    new_page, _ = open_board("builtin:load_step")
    page = new_page()
    for drawer in ("closed", "open"):
        top = page.evaluate("""() => ['conn', 'sim-clock', 'fidelity', 'fps'].map(id => {
            const r = document.getElementById(id).getBoundingClientRect();
            return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.id; })""")
        print(f"  drawer {drawer}: on top there: {top}")
        assert top == ["conn", "sim-clock", "fidelity", "fps"]
        page.click(".ins-toggle")
        page.wait_for_timeout(300)


def test_pens_survive_a_panel_switch(open_board):
    new_page, _ = open_board("builtin:load_step")
    page = new_page("feed")
    pen = '[data-element="feed_recorder_1"] .pen-select >> nth=0'
    page.select_option(pen, "da_pressure")
    page.keyboard.press("3")
    page.keyboard.press("2")
    assert page.input_value(pen) == "da_pressure"


# ------------------------------------------------- alarms on another panel


def test_an_alarm_elsewhere_flashes_its_tab_until_seen_there(open_board):
    """The whole sequence for an operator sitting at the turbine panel."""
    new_page, session = open_board("builtin:load_step")
    page = new_page("turbine")
    run(page)
    assert tab(page, "boiler")["level"] == "none"
    inject(page, "sensor_fault", target="drum_level", kind="bias", bias=-0.25)
    wait_level(page, "boiler", "new")
    state = tab(page, "boiler")
    print(f"\n  boiler tab: {state}; title {page.title()!r}")
    assert state == {"level": "new", "trip": False, "count": "1",
                     "headline": "DRUM LEVEL LOW"}
    assert "(1)" in page.title()
    assert tab(page, "feed")["level"] == tab(page, "turbine")["level"] == "none"

    # ACKNOWLEDGE here must not acknowledge what is not on this panel.
    page.click('[data-element="button_ann_ack"] .push-face')
    page.wait_for_timeout(400)
    assert tab(page, "boiler")["level"] == "new"
    assert dict(session.sim.last_obs.alarms)["DRUM_LVL_LO"] == "active"

    page.click('[data-panel="boiler"]')
    page.click('[data-element="button_ann_ack"] .push-face')
    wait_level(page, "boiler", "standing")
    page.keyboard.press("4")
    assert tab(page, "boiler")["count"] == "1", "still there after leaving the panel"

    inject(page, "sensor_fault", target="drum_level", kind="bias", bias=0.0)
    wait_level(page, "boiler", "cleared")
    page.click('[data-element="button_ann_reset"] .push-face')
    assert tab(page, "boiler")["level"] == "cleared", "RESET is per panel too"
    page.keyboard.press("3")
    page.click('[data-element="button_ann_reset"] .push-face')
    wait_level(page, "boiler", "none")


def test_a_pump_trip_without_a_window_still_lights_the_tab(open_board):
    """CP1_TRIP:overload has no annunciator window; its panel must still call."""
    new_page, _ = open_board("builtin:load_step")
    page = new_page("boiler")
    run(page)
    inject(page, "trip_pump", target="cp1", reason="overload")
    wait_level(page, "feed", "new")
    state = tab(page, "feed")
    print(f"\n  feed tab: {state}")
    assert state["trip"] is True and state["headline"] == "CP1 TRIP OVERLOAD"
    page.click('[data-panel="feed"]')
    page.click('[data-element="button_ann_ack"] .push-face')
    wait_level(page, "feed", "none")


def test_the_casualty_calls_each_panel_in_turn(open_board):
    """The unrecovered casualty, watched from the overview: every tab but the
    overview's lights, each for its own windows."""
    new_page, session = open_board("builtin:cp1_trip_unrecovered")
    page = new_page()
    run(page, 60)
    page.wait_for_function("panel.store.frame.status.state === 'ended'", timeout=30000)
    tabs = {p: tab(page, p) for p in ("feed", "boiler", "turbine")}
    print("\n  " + "\n  ".join(f"{k}: {v}" for k, v in tabs.items()))
    assert tabs["feed"]["trip"] and tabs["boiler"]["trip"]
    assert tabs["boiler"]["headline"] == "DRUM LEVEL LOW LOW"
    assert page.locator('[data-panel="unit"] .tab-alarm').count() == 0
    assert "PLANT DEAD" in page.text_content("#message")
    # The overview has every window, so it may acknowledge them all.
    late = new_page("feed")
    assert "CP1_TRIP:overload" in late.text_content(".fo-value"), "a late window knows"


# ------------------------------------------------------------------ the horn

HORN = "panel.audio.isSounding()"


def low_level(page, bias=-0.25, state="fast"):
    inject(page, "sensor_fault", target="drum_level", kind="bias", bias=bias)
    page.wait_for_function(
        "s => panel.annunciator.windows.DRUM_LVL_LO.state === s", arg=state, timeout=15000)


@pytest.mark.parametrize("button", ["#ins-load", "#ins-reset"])
def test_a_new_plant_stops_the_horn(open_board, button):
    """LOAD and RESET darken every window; the horn used to go on."""
    new_page, _ = open_board("builtin:load_step")
    page = new_page()
    page.click(".ins-toggle")
    run(page)
    low_level(page)
    assert page.evaluate(HORN)
    page.click(button)
    page.wait_for_function(f"!{HORN}", timeout=5000)
    assert not page.evaluate("panel.annunciator.calling()")
    run(page)
    low_level(page)
    assert page.evaluate(HORN), "and it sounds again for the next alarm"


def test_board_reset_of_a_cleared_alarm_stops_the_horn(open_board):
    new_page, _ = open_board("builtin:load_step")
    page = new_page()
    run(page)
    low_level(page)
    low_level(page, bias=0.0, state="slow")
    assert page.evaluate(HORN), "cleared by itself: nobody has responded yet"
    page.click('[data-element="button_ann_reset"] .push-face')
    assert not page.evaluate(HORN)


def test_acknowledging_in_one_window_stops_the_horn_in_all(open_board):
    new_page, _ = open_board("builtin:load_step")
    page, other = new_page("boiler"), new_page()
    run(page)
    low_level(page)
    other.wait_for_function(HORN)
    page.click('[data-element="button_ann_ack"] .push-face')
    other.wait_for_function(f"!{HORN}", timeout=5000)


@pytest.mark.parametrize("acknowledged", [False, True])
def test_the_horn_after_a_lost_connection(open_board, acknowledged):
    """It goes on for an alarm nobody has acknowledged, and only for that."""
    new_page, session = open_board("builtin:load_step")
    page = new_page()
    run(page)
    low_level(page)
    hellos = "n => (panel.__hello ??= panel.store.hello, panel.store.hello !== panel.__hello)"
    page.evaluate(hellos, 0)
    page.evaluate("panel.conn.ws.close()")
    if acknowledged:
        session.submit_action({"alarm.ack": "DRUM_LVL_LO"})
    page.wait_for_function(hellos, arg=0, timeout=10000)
    page.wait_for_function("s => panel.annunciator.windows.DRUM_LVL_LO.state === s",
                           arg="steady" if acknowledged else "fast")
    page.wait_for_timeout(200)
    assert page.evaluate(HORN) is not acknowledged


# --------------------------------------------------------- 0.5.0 equipment


def test_battery_and_solar_controls_reach_the_plant(open_board):
    new_page, session = open_board("builtin:load_step", {**ALL, "start_hour": 11.0})
    page = new_page("solar")
    run(page)

    def press(element, cls):
        page.click(f'[data-element="{element}"] .push-button.{cls} .push-face')

    press("station_battery", "slew-target")
    page.wait_for_function("t => panel.store.frame.loops.battery.gen_target_mw > t",
                           arg=session.sim.last_obs.values["mw_out"] / 1e6 + 0.3)
    page.click('[data-element="station_battery"] [aria-label="MAN"] .push-face')
    page.wait_for_function("panel.store.frame.loops.battery.mode === 'manual'")
    press("station_battery", "slew-power")
    page.wait_for_function("panel.store.frame.values.battery_power > 1e5")
    page.click('[data-element="station_solar"] [aria-label="LOWER"] .push-face')
    page.wait_for_function("panel.store.frame.loops.solar.limit_mw !== null")
    print(f"\n  limit {session.sim.solar_limit / 1e6:.1f} MW, "
          f"battery {session.sim.battery_ctl.manual / 1e6:+.1f} MW")
    assert not [r for r in session.log.records if not r.accepted]


def throw(page, element, side):
    """Throw a switch handle to the left (OPEN, STOP) or right (CLOSE, START)."""
    box = page.locator(f'[data-element="{element}"] .grip-hit').bounding_box()
    page.mouse.move(box["x"] + box["width"] * {"left": 0.2, "right": 0.8}[side],
                    box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.up()


@pytest.mark.parametrize("panel, element, indication", [
    ("turbine", "breaker_nonvital", "nonvital_connected"),
    ("solar", "breaker_solar", "solar_connected"),
    ("solar", "breaker_battery", "battery_connected"),
])
def test_breaker_switch_opens_and_closes(open_board, panel, element, indication):
    new_page, session = open_board("builtin:load_step", ALL)
    page = new_page(panel)
    run(page)

    def wait(closed):
        page.wait_for_function("([i, c]) => panel.store.frame.indications[i] === c",
                               arg=[indication, closed], timeout=10000)
        text = page.text_content(f'[data-element="{element}"] .breaker-state')
        print(f"\n  {element}: {text}")
        assert text == ("CLOSED" if closed else "OPEN")

    wait(True)
    page.click(f'[data-element="{element}"] .breaker-lens')   # an indicator, not a switch
    page.wait_for_timeout(500)
    assert not session.log.records
    throw(page, element, "left")
    wait(False)
    throw(page, element, "right")
    wait(True)
    page.focus(f'[data-element="{element}"] .grip-hit')
    page.keyboard.press("ArrowLeft")
    wait(False)
    assert [r.accepted for r in session.log.records] == [True] * 3


def test_generator_breaker_has_no_switch(open_board):
    new_page, _ = open_board("builtin:load_step", ALL)
    page = new_page("turbine")
    assert page.locator('[data-element="breaker_generator"] .breaker-lens').count() == 1
    assert page.locator('[data-element="breaker_generator"] .grip-hit').count() == 0


def test_tripped_pump_is_reset_and_restarted_from_the_feed_panel(open_board):
    new_page, session = open_board("builtin:load_step")
    page = new_page("feed")
    run(page)
    inject(page, "trip_pump", target="cp1", reason="overload")
    page.wait_for_function("panel.store.frame.indications.cp1_tripped === true", timeout=10000)
    page.click('[data-element="feed_trips_reset"] .push-face')
    page.wait_for_function("panel.store.frame.indications.cp1_tripped === false")
    throw(page, "grip_cp1", "right")
    page.wait_for_function("panel.store.frame.indications.cp1_running === true", timeout=10000)
    print(f"\n  CP-1 {session.sim.disc.pump_modes['cp1']} at t={session.sim.t:.0f} s")


def test_makeup_valve_by_hand(open_board):
    new_page, session = open_board("builtin:load_step")
    page = new_page("feed")
    run(page)
    station = '[data-element="station_makeup"]'
    page.click(f'{station} [aria-label="MAN"] .push-face')
    page.wait_for_function("panel.store.frame.loops.hotwell_level.mode === 'manual'")
    page.click(f'{station} [aria-label="RAISE"] .push-face')
    page.wait_for_function("panel.store.frame.values.makeup_flow > 0.1", timeout=10000)
    valve = page.get_attribute('[data-valve="makeup_valve_pos"]', "class")
    print(f"\n  makeup valve on the mimic: {valve!r}")
    assert "open" in valve


@pytest.mark.parametrize("panel,signals", [
    ("feed", ["makeup_flow", "spill_flow"]), ("solar", ["solar_power", "battery_power"])])
def test_noise_does_not_flicker_the_flow_lines(open_board, panel, signals):
    """Before sunrise with the battery idle and both valves shut, nothing flows
    in these lines; instrument noise alone used to start and stop them."""
    new_page, _ = open_board("builtin:load_step", {**ALL, "noise": True, "start_hour": 2.0})
    page = new_page(panel)
    page.evaluate("""() => {
        window.seen = {lines: {}, readings: {}};
        const prev = {};
        for (const el of document.querySelectorAll('[data-flow]')) {
          const key = el.dataset.flow;
          seen.lines[key] ??= 0;
          let last = el.getAttribute('class');
          new MutationObserver(() => {
            const now = el.getAttribute('class');
            if (now !== last) { seen.lines[key] += 1; last = now; }
          }).observe(el, {attributes: true, attributeFilter: ['class']});
        }
        const h = panel.conn.handlers, frame = h.frame;
        h.frame = m => {
          for (const k in m.values) {
            const on = Math.abs(m.values[k]) > 0.05;
            if (k in prev && prev[k] !== on) seen.readings[k] = (seen.readings[k] ?? 0) + 1;
            prev[k] = on;
          }
          frame(m);
        };
    }""")
    run(page)
    page.wait_for_timeout(8000)
    seen = page.evaluate("seen")
    for k in signals:
        print(f"  {k}: reading crossed 0.05 {seen['readings'].get(k, 0)} times, "
              f"line changed {seen['lines'][k]}")
        assert seen["readings"][k] > 10, "the noise must be there for this to mean anything"
        assert seen["lines"][k] == 0


def test_gauge_glass_is_read_on_request_only(open_board):
    new_page, _ = open_board("builtin:load_step")
    page = new_page("boiler")
    run(page)
    reading = '[data-element="glass_drum"] .glass-reading'
    assert page.text_content(reading).strip() == "NOT READ"
    page.click('[data-element="glass_drum"] .push-face')
    page.wait_for_function(
        "s => document.querySelector(s).textContent.includes('IN')", arg=reading)
    first = page.text_content(reading).strip()
    # The transmitter goes wrong; the glass keeps its old reading, then tells the truth.
    inject(page, "sensor_fault", target="drum_level", kind="bias", bias=-0.25)
    page.wait_for_function("panel.store.frame.values.drum_level < -0.2")
    assert page.text_content(reading).strip() == first
    page.click('[data-element="glass_drum"] .push-face')
    time.sleep(0.3)
    second = page.text_content(reading).strip()
    print(f"\n  glass {first} -> {second}; transmitter "
          f"{page.evaluate('panel.store.formatted(`drum_level`)')} in")
    assert abs(float(second.split()[0])) < 2.0


def test_procedure_book_drives_the_operator(open_board):
    new_page, session = open_board("builtin:load_step")
    page = new_page("feed")
    run(page, 5)
    page.click(".nop-toggle")
    assert "Start cp2" in page.text_content(".nop-page")
    page.select_option("#nop-to", "cp1")
    page.click("#nop-start")
    page.wait_for_function("document.querySelector('#message').textContent.includes('REFUSED')")
    page.select_option("#nop-to", "cp2")
    page.click("#nop-start")
    page.wait_for_function("panel.store.frame.indications.cp2_running", timeout=10000)
    assert page.locator(".nop-page li.current").count() == 1
    page.click("#nop-stop")
    page.wait_for_function("panel.store.frame.status.procedure === null")
    assert session.sim.disc.pump_modes["cp1"] == "running"


def test_loading_a_solar_scenario_brings_its_plant(open_board):
    new_page, session = open_board("builtin:load_step")
    page = new_page()
    assert page.locator(".panel-tab").count() == 4
    page.click(".ins-toggle")
    page.select_option("#ins-scenario", "local:solar_evening")
    assert page.is_checked("#ins-solar") and page.is_checked("#ins-battery")
    page.click("#ins-load")
    page.wait_for_function("document.querySelectorAll('.panel-tab').length === 5")
    print(f"\n  {page.text_content('#fidelity')} at {page.text_content('#time-of-day').strip()}")
    assert page.text_content("#time-of-day").strip() == "15:00"
    assert session.sim.options == {"solar", "battery"}
