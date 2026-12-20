"""
The simulator as a process of its own (phase 0-4d3, docs/architecture/21_phase0_engine_split.md §14.8):

    python -m sim --scenario WAO1                  # the simulator and the core, on DDS
    python -m ui.app --remote                      # a console that joins it (another terminal)

With --separate-core the core runs in a process of its own (phase 0-6c6e), started first or later:

    python -m corehost                             # the operational core
    python -m sim --separate-core                  # the simulator, which waits for the core

A recorded session is then written in two parts in logs/ (phase 0-6c6f, user decision "코어가 자기 부분을 씀"):
the simulator's truth part (session_<scenario>_<time>.truth.ndjson) and, under the same name, the core's part
(.core.ndjson, in the core's --log-dir). recording.merge joins them into the session log:

    python -m recording.merge logs/NAME.core.ndjson logs/NAME.truth.ndjson -o logs/NAME.jsonl

Both use ATC_BUS=dds and the partition ATC_BUS_PARTITION (atc-local when unset). The simulator
runs the session in real time at its speed; a console steers it only with SimControl, and may
come, go and come again (what it needs is kept for it on the bus). The simulator runs until it
is stopped (Ctrl+C), also after the session is complete (a console may load another).
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time

from bus import default_bus, topics
from sim.cli import LOCAL_PARTITION, add_session_arguments, host_from_args, use_dds

RATE_HZ = 30.0                  # pacing: how often the simulator looks at the clock and its requests


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sim", description="MCRC WAO training simulator (no screen)")
    add_session_arguments(parser)
    parser.add_argument("--paused", action="store_true", help="start paused (a console resumes or steps it)")
    parser.add_argument("--exit-when-complete", action="store_true", help="stop once the session is complete")
    parser.add_argument("--max-seconds", type=float, default=None, help="stop after this many wall seconds")
    parser.add_argument("--separate-core", action="store_true",
                        help="the core runs in a process of its own (python -m corehost)")
    parser.add_argument("--core-wait", type=float, default=120.0,
                        help="with --separate-core: seconds to wait for the core before a session starts")
    # the console's own options when it starts the simulator for itself (python -m ui.app --spawn-sim)
    parser.add_argument("--from-console", action="store_true", help=argparse.SUPPRESS)
    argv = sys.argv[1:] if argv is None else list(argv)
    if "--from-console" in argv:
        args, _console_only = parser.parse_known_args(argv)
    else:
        args = parser.parse_args(argv)
    if args.separate_core and args.replay_session:
        parser.error("--separate-core does not replay a session yet (--replay-session)")
    partition = use_dds(parser, "python -m sim")
    if args.separate_core:
        print(f"simulator: waiting for the core (python -m corehost) on DDS partition {partition}", flush=True)
    bus = default_bus()
    bus.retain = topics.RETAINED         # a console that joins later gets the picture, also while paused
    host = host_from_args(args, parser, bus, paused=args.paused)
    join = "python -m ui.app --remote"
    if partition != LOCAL_PARTITION:
        join = f"ATC_BUS=dds ATC_BUS_PARTITION={partition} {join}"
    print(f"simulator: {host.scenario_name} on DDS partition {partition} (a console joins with: {join})", flush=True)

    stop = False

    def _stop(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    # a simulator a console started stops with it, also when the console could not stop it
    parent = os.getppid() if args.from_console else None
    started = last = time.monotonic()
    period = 1.0 / RATE_HZ
    try:
        while not stop:
            now = time.monotonic()
            host.pump(now - last)
            last = now
            if args.exit_when_complete and host.is_finished():
                break
            if args.max_seconds is not None and now - started >= args.max_seconds:
                break
            if parent is not None and os.getppid() != parent:
                break
            time.sleep(max(0.0, period - (time.monotonic() - now)))
    finally:
        host.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
