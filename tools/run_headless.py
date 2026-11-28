"""
Run a WAO session headless with the rule-based agent and record a
JSONL session (dataset generation / regression).

    python -m tools.run_headless --position WAO3 --difficulty HARD --seed 7 --out logs/wao3.jsonl
    python -m tools.run_headless --position WAO6 --seeds 1-50 --out-dir logs/batch
    python -m tools.run_headless --position WAO1 --plan plans/plan_x.json --start 13:00
    python -m tools.run_headless --script --seed 7          # fixed WAO1 scenario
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


def make_scenario(args, seed: int):
    if args.script:
        return WAOScenario(position="WAO1", seed=seed), "WAO1-SCRIPT"
    hh, mm = (int(v) for v in args.start.split(":"))
    config = WAOSessionConfig(
        position=args.position,
        difficulty=args.difficulty,
        start_clock_s=hh * 3600.0 + mm * 60.0,
        duration_s=args.duration * 60.0,
        seed=seed,
        day_plan=DayPlan.load(args.plan) if args.plan else None,
        observation=args.observation,
    )
    return WAOTrainingScenario(config=config), args.position


def run(args, seed: int, out: str | None, verbose: bool = True):
    scenario, name = make_scenario(args, seed)
    engine = SimulationEngine(world=World(), scenario=scenario)
    operations = engine.world.operations
    agent = RuleBasedWAO(operations.airspace, operations.trainee_position)
    engine.set_controllers([agent])

    recorder = None
    if out:
        recorder = SessionRecorder(
            out,
            scenario=name,
            seed=seed,
            position=operations.trainee_position,
            controller="RuleBasedWAO",
            metadata={"session": operations.session_config},
        )
        engine.recorder = recorder

    while not engine.is_finished():
        engine.tick()

    result = engine.result()
    if recorder is not None:
        recorder.close(result)
    if verbose:
        print(
            f"{name} seed={seed} t={engine.time:.0f}s score={result.final_score:.1f} "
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
    parser.add_argument("--observation", default="RADAR", choices=["RADAR", "IDEAL"])
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--seeds", type=str, default=None, help="range, e.g. 1-20")
    parser.add_argument("--out", type=str, default=None)
    parser.add_argument("--out-dir", type=str, default="logs/batch")
    args = parser.parse_args()

    if args.seeds:
        start, end = (int(x) for x in args.seeds.split("-"))
        tag = "script" if args.script else f"{args.position}_{args.difficulty}"
        for seed in range(start, end + 1):
            run(args, seed, os.path.join(args.out_dir, f"{tag}_seed{seed}.jsonl"))
    else:
        run(args, args.seed, args.out)


if __name__ == "__main__":
    main()
