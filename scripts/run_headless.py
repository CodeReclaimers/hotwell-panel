#!/usr/bin/env python3
"""Run a scenario without a browser and print its events.

    python scripts/run_headless.py local:solar_evening
    python scripts/run_headless.py local:solar_evening --procedure NOP-05 target_mw=54

The same session code as the live panel, stepped as fast as it goes. For checking
what a scenario does before putting an operator in front of it: with nobody at
the controls, or with one procedure carried out by the background operator.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from hotwell_panel.session import RUNNING, SimSession


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario", help="reference, e.g. builtin:load_step")
    ap.add_argument("--scenarios-dir", type=Path, default=Path("scenarios"))
    ap.add_argument("--procedure", nargs="+", metavar=("ID", "NAME=VALUE"),
                    help="start this procedure at the beginning")
    args = ap.parse_args()
    s = SimSession(local_scenarios=args.scenarios_dir)
    s.load(args.scenario)
    s.set_speed(1200)
    s.run()
    if args.procedure:
        proc_id, *params = args.procedure
        s.start_procedure(proc_id, dict(p.split("=", 1) for p in params))
    n = 0
    while s.state == RUNNING:
        frame, events, _ = s.tick()
        for e in events:
            print(f"{e.t:9.2f}  {e.text}", flush=True)
        n += 1
        if n % 30 == 0:
            v = frame.values
            extra = "".join(f"  {k} {v[k] * f:.2f}" for k, f in (
                ("solar_power", 1e-6), ("battery_power", 1e-6), ("battery_charge", 1.0)) if k in v)
            print(f"{frame.t:9.2f}  -- mw_out {v['mw_out'] / 1e6:.1f}  "
                  f"f {v['frequency']:.2f}{extra}", flush=True)
    print(f"ended at {s.sim.t:.2f} s: {s.status()['end_reason']}")


if __name__ == "__main__":
    main()
