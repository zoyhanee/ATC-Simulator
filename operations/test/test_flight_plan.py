"""
Flight strips and MOA timeline of the trainee WAO.
"""

from controller.rule_based_wao import RuleBasedWAO
from operations.flight_plan import build_flight_plan
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario


def scripted():
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    return engine, engine.world.operations


def test_strips_cover_only_the_trainee_positions_sorties() -> None:
    engine, ops = scripted()
    view = build_flight_plan(ops, engine.world, engine.time)
    callsigns = {s.callsign for s in view.strips}
    assert callsigns == {"FALCON01", "EAGLE11", "SABER21", "TIGER31"}   # not the MOA occupants
    assert all(s.phase == "SCHED" for s in view.strips)
    assert [s.callsign for s in view.strips] == sorted(callsigns, key=lambda c: next(x.eta for x in view.strips if x.callsign == c))


def test_planned_entry_behind_an_occupant_shows_a_wait_and_a_conflict() -> None:
    engine, ops = scripted()
    for _ in range(320):          # VIPER11 overrun in MOA 1 reported at 300 s
        engine.tick()
    view = build_flight_plan(ops, engine.world, engine.time)
    falcon = next(s for s in view.strips if s.callsign == "FALCON01")
    release = ops.board.status("MOA 1").expected_release_time
    assert falcon.free_time == release
    assert falcon.expected_wait_s == release - falcon.eta
    assert falcon.advice == "REASSIGN?"
    bars = view.timeline["MOA 1"]
    assert bars[0].kind == "OCCUPIED" and bars[0].callsign == "VIPER11" and not bars[0].own
    # the scripted delay is a reported extension: drawn from the release it replaced
    assert bars[0].overrun_from is not None and bars[0].overrun_from < bars[0].end == release
    own = [b for b in bars if b.callsign == "FALCON01"][0]
    assert own.conflict and own.start == release
    # TIGER31 also planned in MOA 1: queued behind FALCON01
    tiger = next(s for s in view.strips if s.callsign == "TIGER31")
    assert tiger.free_time >= falcon.end_time


def test_phases_follow_the_sortie_through_the_session() -> None:
    engine, ops = scripted()
    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO1")])
    seen: dict[str, set[str]] = {}
    while not engine.is_finished():
        engine.tick()
        for strip in build_flight_plan(ops, engine.world, engine.time).strips:
            seen.setdefault(strip.callsign, set()).add(strip.phase)
    for phases in seen.values():
        assert {"SCHED", "WC"} <= phases
        assert phases & {"WAO", "HOLD", ">WC"}
    falcon = build_flight_plan(ops, engine.world, engine.time, include_done=True)
    assert any(s.reassigned for s in falcon.strips if s.callsign == "FALCON01")


def test_generated_session_has_strips_for_every_own_sortie() -> None:
    cfg = WAOSessionConfig(position="WAO6", difficulty="SURGE", duration_s=7200, seed=3)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    view = build_flight_plan(ops, engine.world, 0.0)
    own = [s for s in ops.sorties.values() if not s.initial_moa_occupant]
    assert len(view.strips) == len(own)
    assert {s.base_id for s in view.strips} <= {"YECHEON", "DAEGU", "SACHEON"}
    assert set(view.timeline) == set(ops.airspace.moas)
