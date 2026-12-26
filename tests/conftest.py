"""Shared pytest options and the browser fixture for the panel tests."""
from __future__ import annotations

import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest


@contextmanager
def serve(tmp_path, scenario, fidelity=None):
    """The real server on a free port, in a thread, paused at t = 0."""
    import uvicorn

    from hotwell_panel.server import create_app
    from hotwell_panel.session import SimSession

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    session = SimSession(local_scenarios=Path("scenarios"), sessions_dir=tmp_path)
    srv = uvicorn.Server(uvicorn.Config(
        create_app(session), host="127.0.0.1", port=port, log_level="error"))
    session.load(scenario, fidelity)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    assert srv.started
    yield f"http://127.0.0.1:{port}/", session
    srv.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def open_board(tmp_path):
    """open_board(scenario, fidelity) -> (new_page, session). new_page(hash) opens
    one more browser window on the same server."""
    api = pytest.importorskip("playwright.sync_api", reason="playwright not installed")
    from hotwell_panel.server import DIST
    if not (DIST / "index.html").is_file():
        pytest.skip("client/dist not built (cd client && npm run build)")
    errors: list[str] = []
    with api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"chromium unavailable: {exc}")
        servers = []

        def start(scenario, fidelity=None):
            ctx = serve(tmp_path, scenario, fidelity)
            url, session = ctx.__enter__()
            servers.append(ctx)

            def new_page(panel=""):
                pg = browser.new_page(viewport={"width": 1600, "height": 1000})
                pg.on("pageerror", lambda e: errors.append(str(e)))
                pg.goto(url + (f"#{panel}" if panel else ""))
                pg.wait_for_function("window.panel && window.panel.store.frame !== null",
                                     timeout=15000)
                return pg
            return new_page, session

        yield start
        browser.close()
        for ctx in servers:
            ctx.__exit__(None, None, None)
    assert errors == [], errors


def pytest_addoption(parser):
    parser.addoption(
        "--regen-goldens", action="store_true", default=False,
        help="rewrite facegen golden files (do this deliberately on a "
             "hotwell revision that moves a setpoint)")
