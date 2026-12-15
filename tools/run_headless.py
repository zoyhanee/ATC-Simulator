"""
Run a WAO session headless with the rule-based agent and record a
JSONL session (dataset generation / regression).

    python -m tools.run_headless --position WAO3 --difficulty HARD --seed 7 --out logs/wao3.jsonl
    python -m tools.run_headless --position WAO6 --seeds 1-50 --out-dir logs/batch
    python -m tools.run_headless --position WAO1 --plan plans/plan_x.json --start 13:00
    python -m tools.run_headless --script --seed 7          # fixed WAO1 scenario

Real civil traffic recorded while playing (a console session log) or by
tools.collect_adsb can replace the generated civil traffic; the snapshots
are recorded in the new log, which therefore replays on its own:

    python -m tools.run_headless --position WAO1 --civil logs/session_WAO1_x.jsonl --seeds 1-5
    python -m tools.run_headless --position WAO6 --civil data/adsb/adsb_20261212.jsonl --civil-start 20

--no-separation: the agent never resolves conflicts (open-loop), so the
conflicts it would have resolved happen - labels for conflict probes
(tools.eval_conflicts).
"""

from __future__ import annotations

import argparse
import os

from controller.rule_based_wao import RuleBasedWAO
from recording.session_recorder import SessionRecorder
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import DIFFICULTIES, WAOSessionConfig
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario
from operations.day_plan import DayPlan
from sim.live_traffic import LiveTrafficManager
from traffic.feed import ScheduledFeed
from traffic.providers import open_replay_provider


def make_civil(args):
    if not args.civil:
        return None
    provider = open_replay_provider(args.civil, start_s=args.civil_start * 60.0)
    return LiveTrafficManager(ScheduledFeed(provider), record=True)


def make_scenario(args, seed: int):
    if args.script:
        return WAOScenario(position="WAO1", seed=seed, live_traffic=make_civil(args)), "WAO1-SCRIPT"
    hh, mm = (int(v) for v in args.start.split(":"))
    config = WAOSessionConfig(
        position=args.position,
        difficulty=args.difficulty,
        start_clock_s=hh * 3600.0 + mm * 60.0,
        duration_s=args.duration * 60.0,
        seed=seed,
        day_plan=DayPlan.load(args.plan) if args.plan else None,
        observation=args.observation,
        encounters=args.encounters,
    )
    return WAOTrainingScenario(config=config, live_traffic=make_civil(args)), args.position


def run(args, seed: int, out: str | None, verbose: bool = True):
    for option, default in (("civil", None), ("civil_start", 0.0), ("no_separation", False),
                            ("encounters", False), ("scoring", False), ("parts", False)):
        if not hasattr(args, option):     # callers built before these options
            setattr(args, option, default)
    scenario, name = make_scenario(args, seed)
    engine = SimulationEngine(world=World(), scenario=scenario)
    engine.scoring_enabled = args.scoring
    operations = engine.world.operations
    agent = RuleBasedWAO(operations.airspace, operations.trainee_position, resolve_conflicts=not args.no_separation)
    engine.set_controllers([agent])

    recorder = None
    if out:
        recorder = SessionRecorder(
            out,
            scenario=name,
            seed=seed,
            position=operations.trainee_position,
            controller="RuleBasedWAO",
            metadata={
                "session": operations.session_config,
                "civil_traffic": "REPLAY" if args.civil else "SIM",
                "replay_of": args.civil,
                "civil_start_s": args.civil_start * 60.0 if args.civil else None,
                "agent": {"name": "RuleBasedWAO", "resolve_conflicts": not args.no_separation},
                "scoring": args.scoring,
            },
            parts=args.parts,
        )
        engine.recorder = recorder

    while not engine.is_finished():
        engine.tick()

    result = engine.result()
    if recorder is not None:
        recorder.close(result)
    if verbose:
        print(
            f"{name} seed={seed} t={engine.time:.0f}s "
            f"score={'off' if result.final_score is None else format(result.final_score, '.1f')} "
            f"success={result.success} ({result.reason})"
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--position", default="WAO1", choices=["WAO1", "WAO2", "WAO3", "WAO5", "WAO6"])
    parser.add_argument("--difficulty", default="NORMAL", choices=list(DIFFICULTIES))
    parser.add_argument("--start", default="09:00")
    parser.add_argument("--duration", type=float, default=60.0, help="minutes")
    parser.add_argument("--script", action="store_true", help="fixed WAO1 scenario")
    parser.add_argument("--plan", default=None, help="day flight plan JSON (default: generated)")
    parser.add_argument("--observation", default="RADAR_NET", choices=["RADAR_NET", "RADAR", "IDEAL"],
                        help="RADAR_NET long-range radar sites (default), RADAR older single radar, IDEAL truth")
    parser.add_argument("--civil", default=None, help="real civil traffic: session log or collect_adsb file")
    parser.add_argument("--civil-start", type=float, default=0.0, help="minutes into the civil recording")
    parser.add_argument("--no-separation", action="store_true", help="agent never resolves conflicts (open-loop)")
    parser.add_argument("--encounters", action="store_true",
                        help="a converging civil flight for each trainee sortie in transit (sim.encounters)")
    parser.add_argument("--scoring", action="store_true", help="keep the score (off by default)")
    parser.add_argument("--parts", action="store_true",
                        help="also write the core and truth parts of the log (recording.merge joins them)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--seeds", type=str, default=None, help="range, e.g. 1-20")
    parser.add_argument("--out", type=str, default=None)
    parser.add_argument("--out-dir", type=str, default="logs/batch")
    args = parser.parse_args()

    if args.seeds:
        start, end = (int(x) for x in args.seeds.split("-"))
        tag = "script" if args.script else f"{args.position}_{args.difficulty}"
        tag += "_civil" if args.civil else ""
        tag += "_open" if args.no_separation else ""
        tag += "_enc" if args.encounters else ""
        for seed in range(start, end + 1):
            run(args, seed, os.path.join(args.out_dir, f"{tag}_seed{seed}.jsonl"))
    else:
        run(args, args.seed, args.out)


if __name__ == "__main__":
    main()
