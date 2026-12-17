"""
A session's scenario rebuilt from what defines it: the setup's scenario
name, the seed, the trainee position and the session's settings
(`SessionPlan.session_config`, recorded with a session and sent in
`SessionInfo.config_json`).

Two readers: a replay rebuilds a recorded session from its log header
(replay.replay_session), and the core rebuilds the running session's
plan from the simulator's SessionInfo (phase 0-6c5o, user decision
2026-12-17 "코어가 설정으로 다시 만듦"): the same data files and the same
random draws give the plan the simulator built, so a core in a process
of its own needs no plan objects from the simulator.
"""

from __future__ import annotations

import json
from dataclasses import replace

from runtime.world import World

WAO_IDS = ("WAO1", "WAO2", "WAO3", "WAO5", "WAO6")
DRILL_IDS = ("DRILL-TRANSIT", "DRILL-CONFLICT")


def scenario_for(setup: str, *, seed: int | None, position: str | None, session: dict,
                 live_traffic=None, live_civil: bool = False):
    """
    The scenario of a session: `setup` names it as a simulator setup does (WAO1 ... WAO6,
    WAO1-SCRIPT, DRILL-TRANSIT, DRILL-CONFLICT; a log of the script may name it WAO1).
    `live_traffic` is the simulator's real civil traffic (a replay's recorded feed);
    `live_civil` says the session's civil traffic is live where this side holds no feed
    (the core): either way the plan has no simulated civil flights.
    """

    known = setup in WAO_IDS or setup in ("WAO1-SCRIPT", "WAO1", *DRILL_IDS)
    observation = session.get("observation", "IDEAL")       # a log without it was observed as IDEAL
    if known and observation != "RADAR_NET":
        raise ValueError(f"a session observed as {observation} cannot be replayed or rebuilt "
                         "(the IDEAL and single RADAR observations were retired, phase 0-6b4b)")
    if setup in WAO_IDS and session.get("day_plan"):
        from operations.day_plan import DayPlan
        from scenario.sortie_plan import WAOSessionConfig
        from scenario.wao_training_scenario import WAOTrainingScenario

        plan = DayPlan.from_dict(session["day_plan"])
        config = WAOSessionConfig(
            position=session.get("position", setup),
            difficulty=session.get("difficulty", "NORMAL"),
            start_clock_s=float(session.get("start_clock_s", _clock(session.get("start_clock", "09:00")))),
            duration_s=float(session.get("duration_s", 3600.0)),
            seed=int(session.get("seed", seed or 0)),
            observation=observation,
            day_plan=plan,
            encounters=bool(session.get("encounters", False)),
            encounter_params=session.get("encounter_params"),
            radar_sites=session.get("radar_sites"),
        )
        return WAOTrainingScenario(config=config, live_traffic=live_traffic, live_civil=live_civil)
    if setup in ("WAO1-SCRIPT", "WAO1") or setup in WAO_IDS:
        from scenario.wao_scenario import WAOScenario

        return WAOScenario(position=position or "WAO1", seed=7 if seed is None else seed, live_traffic=live_traffic,
                           live_civil=live_civil, radar_sites=session.get("radar_sites"))
    if setup in DRILL_IDS:
        from scenario.drill_scenario import DrillScenario

        return DrillScenario(drill=setup.removeprefix("DRILL-"), position=position or "WAO1",
                             seed=int(session.get("seed", 7 if seed is None else seed)), live_traffic=live_traffic,
                             live_civil=live_civil,
                             encounter_params=session.get("encounter_params") or {},
                             observation=observation, radar_sites=session.get("radar_sites"))
    raise ValueError(f"scenario {setup!r} cannot be rebuilt (the ARRIVAL / CONFLICT demos were retired, phase 0-3e)")


def session_plan(info):
    """
    The plan of the session that `info` (bus SessionInfo) announces, built as the simulator
    built it (phase 0-6c5o). The plan's settings are the ones received, and so is the day
    plan's source (a day plan read back from its record would say FILE), set before the
    core builds anything from the plan.
    """

    session = json.loads(info.config_json or "{}")
    scenario = scenario_for(info.setup, seed=info.seed, position=info.trainee_position or None,
                            session=session, live_civil=info.live_civil)
    scenario.initialize(World())
    plan = replace(scenario.plan, session_config=session)
    day_plan = session.get("day_plan")
    if plan.day_plan is not None and isinstance(day_plan, dict) and day_plan.get("source"):
        plan.day_plan.source = day_plan["source"]
    return plan


def _clock(text: str) -> float:
    hh, mm = (int(v) for v in text.split(":"))
    return hh * 3600.0 + mm * 60.0
