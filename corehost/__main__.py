"""
The operational core as a process of its own (phase 0-6c6e, docs/architecture/21_phase0_engine_split.md,
user decision "따로 띄움"):

    python -m corehost                             # the core (one terminal)
    python -m sim --separate-core                  # the simulator, which waits for it (another terminal)
    python -m ui.app --remote                      # a console that watches (optional)

All use ATC_BUS=dds and the partition ATC_BUS_PARTITION (atc-local when unset). The core opens each session the
simulator announces, rebuilding its plan from the announcement (scenario.session_rebuild.session_plan), answers the
simulator's markers, and ends the session when its simulator withdraws it or announces another. It may start before
the simulator or after it (the simulator waits), and outlives it: a simulator started again finds it. A step that
raises is reported and the core goes on (its simulator stops waiting for the answer). It runs until it is stopped
(Ctrl+C).

A session the simulator records (phase 0-6c6f, user decision "코어가 자기 부분을 씀"): the core writes its part of
the log in --log-dir (logs/ when unset), under the name and with the header the session announced
(NAME.core.ndjson); the simulator writes the truth part (NAME.truth.ndjson) and recording.merge joins the two.
--no-record writes nothing.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
import traceback

import userdata
from bus import default_bus, topics, use_dds
from recording.parts import core_part_recorder
from runtime.core_process import CoreProcess
from scenario.session_rebuild import session_plan
from traffic.routes import RouteLookup

IDLE_S = 0.001                  # how long the core sleeps when no marker of the simulator came


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m corehost", description="the operational core on the bus")
    parser.add_argument("--live-url", default=None,
                        help="ADSBExchange-v2 compatible API base URL for the live flights' routes (default adsb.lol)")
    parser.add_argument("--no-routes", action="store_true", help="do not look the live flights' routes up")
    parser.add_argument("--wait", type=float, default=60.0,
                        help="seconds to wait, as a session opens, for the simulator to read what the core sends")
    parser.add_argument("--max-seconds", type=float, default=None, help="stop after this many wall seconds")
    parser.add_argument("--log-dir", default=userdata.location("sessions", "logs"),
                        help="where the core writes its part of a recorded session (logs/, or ATC_SIM_DATA_DIR/sessions)")
    parser.add_argument("--no-record", action="store_true", help="write no part of a recorded session")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    partition = use_dds(parser, "python -m corehost")
    bus = default_bus()
    bus.retain = topics.RETAINED        # a console that joins later gets the core's picture
    routes = None if args.no_routes else (RouteLookup(base_url=args.live_url) if args.live_url else RouteLookup())
    recorder_for = None if args.no_record else core_part_recorder(args.log_dir)
    process = CoreProcess(bus, session_plan, route_lookup=routes, separate=True, wait_s=args.wait,
                          recorder_for=recorder_for)
    if routes is not None:
        routes.start()          # (it asks only for the live flights a session has)
    print(f"core: on DDS partition {partition}, waiting for a simulator (python -m sim --separate-core)", flush=True)

    stop = False

    def _stop(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    started = time.monotonic()
    side = process.side
    session = None
    try:
        while not stop:
            try:
                answered = side.pump()
            except Exception as error:  # noqa: BLE001 - reported; the next marker or session goes on
                print(f"core: tick {process.clock.tick}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
                if os.environ.get("ATC_CORE_DEBUG"):
                    traceback.print_exc()
                answered = 0
            if side.session is not session:
                if session is not None:
                    print(f"core: session {session.session_id} ended", flush=True)
                if side.session is not None:
                    print(f"core: session {side.session.session_id} opened", flush=True)
                    if side.recorder is not None:
                        print(f"core: recording the core part in {side.recorder.path}", flush=True)
                session = side.session
            if args.max_seconds is not None and time.monotonic() - started >= args.max_seconds:
                break
            if not answered:
                time.sleep(IDLE_S)
    finally:
        try:
            process.close()
        finally:
            if routes is not None:
                routes.stop()
            bus.close()
        print("core: stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
