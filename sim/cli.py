"""
Command-line options of a training session (phase 0-4d3,
docs/architecture/21_phase0_engine_split.md §14.8).

The simulator owns the session: scenario, plan, traffic, AI, recorder. Its options are the
same whether it runs inside the console (python -m ui.app) or as a process of its own
(python -m sim), so both parse them here and build the SimulatorHost the same way.
"""

from __future__ import annotations

import argparse
import os

from operations.day_plan import DayPlan
from scenario.session_setup import SessionSetup
from scenario.sortie_plan import DIFFICULTIES
from scenario.wao_training_scenario import WAOSessionConfig
from sim.host import SCENARIOS, WAO_IDS, SimulatorHost

# the DDS partition of a simulator and the consoles that join it, when ATC_BUS_PARTITION is not set
LOCAL_PARTITION = "atc-local"


def add_session_arguments(parser: argparse.ArgumentParser) -> None:
    """The session's options (the simulator's), shared by python -m sim and python -m ui.app."""
    parser.add_argument("--scenario", default="WAO1", choices=SCENARIOS,
                        help="WAO1/2/3/5/6: generated session; WAO1-SCRIPT: fixed WAO1 scenario; "
                             "DRILL-TRANSIT / DRILL-CONFLICT: short WAO1 drills")
    parser.add_argument("--difficulty", default="NORMAL", choices=list(DIFFICULTIES))
    parser.add_argument("--start", default="09:00", help="local time at T+0, HH:MM")
    parser.add_argument("--duration", type=float, default=60.0, help="session length, minutes")
    parser.add_argument("--daily", action="append", default=[], metavar="BASE=N",
                        help="sorties (aircraft) per day of a base, e.g. SEOSAN=60 "
                             "(default: national total split by BASE_SORTIE_WEIGHT)")
    parser.add_argument("--observation", default="RADAR_NET", choices=["RADAR_NET", "RADAR", "IDEAL"],
                        help="what the trainee / AI sees: radar picture (default) or ground truth")
    parser.add_argument("--plan", default=None, help="day flight plan JSON (plans/...) to fly")
    parser.add_argument("--replay-session", default=None, help="replay a recorded session log (read-only)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--ai", action="store_true", help="start with the AI WAO enabled")
    parser.add_argument("--encounters", action="store_true",
                        help="separation training: a converging civil flight for each of your sorties in transit")
    parser.add_argument("--scoring", action="store_true", help="keep the score (off by default)")
    parser.add_argument("--no-record", action="store_true", help="do not write a session log")
    parser.add_argument("--live", action="store_true", help="real civil traffic from adsb.lol (real time)")
    parser.add_argument("--replay", default=None, help="replay civil traffic recorded in a session .jsonl")
    parser.add_argument("--live-interval", type=float, default=10.0, help="ADS-B poll interval in seconds")
    parser.add_argument("--live-url", default=None, help="ADSBExchange-v2 compatible API base URL (default adsb.lol)")


def session_config(args, parser: argparse.ArgumentParser) -> WAOSessionConfig:
    hh, mm = (int(v) for v in args.start.split(":"))
    daily = {}
    for item in args.daily:
        base, value = item.split("=")
        daily[base.strip().upper()] = float(value)
    day_plan = None
    if args.plan:
        day_plan = DayPlan.load(args.plan)
        errors = day_plan.errors()
        if errors:
            parser.error(f"{args.plan}: {len(errors)} plan errors, first: {errors[0].message}")
        day_plan.confirmed = True
    return WAOSessionConfig(
        day_plan=day_plan,
        position=args.scenario if args.scenario in WAO_IDS else "WAO1",
        difficulty=args.difficulty,
        daily_sorties=daily or None,
        start_clock_s=hh * 3600.0 + mm * 60.0,
        duration_s=args.duration * 60.0,
        seed=args.seed,
        observation=args.observation,
        encounters=args.encounters,
    )


def traffic_of(args) -> str:
    return "REPLAY" if args.replay else ("LIVE" if args.live else "SIM")


def host_from_args(args, parser: argparse.ArgumentParser, bus, paused: bool = False) -> SimulatorHost:
    """The simulator of the session the options describe, on `bus`."""
    setup = SessionSetup(scenario=args.scenario, config=session_config(args, parser), traffic=traffic_of(args),
                         ai=args.ai, seed=args.seed)
    return SimulatorHost(
        bus, setup, record=not args.no_record, scoring=args.scoring, replay_session=args.replay_session,
        replay_path=args.replay, live_interval_s=args.live_interval, live_url=args.live_url, paused=paused,
    )


def use_dds(parser: argparse.ArgumentParser, what: str) -> str:
    """
    A simulator and a console in two processes meet on DDS: ATC_BUS=dds (set here when unset)
    and one partition (ATC_BUS_PARTITION, LOCAL_PARTITION when unset). The partition.
    """
    kind = os.environ.get("ATC_BUS", "").strip().lower()
    if kind not in ("", "dds"):
        parser.error(f"{what} needs the DDS bus (ATC_BUS=dds), not ATC_BUS={kind}")
    os.environ["ATC_BUS"] = "dds"
    return os.environ.setdefault("ATC_BUS_PARTITION", LOCAL_PARTITION)
