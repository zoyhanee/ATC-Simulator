"""
The AI WAO as a process of its own (phase 0-5b, docs/architecture/21_phase0_engine_split.md §15.2):

    python -m sim --scenario WAO1                  # the simulator and the core, on DDS
    python -m agent                                # the AI WAO of the session's position (another terminal)
    python -m ui.app --remote                      # a console that watches (optional)

All use ATC_BUS=dds and the partition ATC_BUS_PARTITION (atc-local when unset). The agent sees
only the core's messages and acts only with ControlInput; it may start before the simulator or
join a running session, and follows a new session when one is loaded. While the simulator's own
AI WAO is on (python -m sim --ai, or the instructor's AI button) the agent holds back. It runs
until it is stopped (Ctrl+C).
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time

from agent.runner import BusAgent
from bus import default_bus, use_dds

RATE_HZ = 50.0                  # how often the agent looks for the core's next tick
REPORT_S = 30.0                 # how often it prints what it did


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agent", description="AI WAO (rule-based) on the bus")
    parser.add_argument("--position", default=None,
                        help="the control position to staff (default: the session's trainee position)")
    parser.add_argument("--no-separation", action="store_true",
                        help="do not resolve conflicts (hand-offs, transit and MOA only)")
    parser.add_argument("--max-seconds", type=float, default=None, help="stop after this many wall seconds")
    parser.add_argument("--quiet", action="store_true", help="no periodic report")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO if os.environ.get("ATC_AGENT_DEBUG") else logging.WARNING, format="agent: %(levelname)s %(message)s")
    partition = use_dds(parser, "python -m agent")
    bus = default_bus()
    agent = BusAgent(bus, position=args.position, resolve_conflicts=not args.no_separation)
    print(f"agent: RuleBasedWAO on DDS partition {partition}, position "
          f"{args.position or 'of the session'}", flush=True)

    stop = False

    def _stop(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    started = reported = time.monotonic()
    period = 1.0 / RATE_HZ
    held_back = False
    try:
        while not stop:
            now = time.monotonic()
            agent.step()
            if agent.simulator_ai != held_back:
                held_back = agent.simulator_ai
                print("agent: the simulator's own AI WAO is on, holding back" if held_back
                      else "agent: the simulator's own AI WAO is off, acting", flush=True)
            if not args.quiet and now - reported >= REPORT_S:
                reported = now
                print(f"agent: tick {agent.picture.tick}, position {agent.acting_position}, "
                      f"inputs {agent.sent}, held {agent.held}, failed {agent.failed}", flush=True)
            if args.max_seconds is not None and now - started >= args.max_seconds:
                break
            time.sleep(max(0.0, period - (time.monotonic() - now)))
    finally:
        agent.close()
        print(f"agent: stopped (inputs {agent.sent}, held {agent.held}, failed {agent.failed})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
