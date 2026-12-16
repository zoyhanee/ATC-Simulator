"""
CDCM (mission symbol I / A after airborne) and Commit.
"""

import json

from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import CancelCommitCommand, CommitCommand
from controller.rule_based_wao import RuleBasedWAO
from knowledge.location import Location
from operations.cdcm import CDCM_DUE_S, DIVERT_MARGIN_MIN, SIM_CDCM_DELAY_S, assess
from replay.replay_session import ReplaySession
from replay.test.test_replay import H, events, record
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario

BASE = Location(36.63, 127.50)
MOA = Location(36.90, 127.90)


def _assess(kind="MOA", type_="F15K", fuel=110.0, mission_min=40.0):
    return assess(kind=kind, aircraft_type=type_, fuel_min=fuel, location=BASE, moa_entry=MOA,
                  mission_remaining_s=mission_min * 60.0, home=BASE)


def test_assessment() -> None:
    long = _assess(fuel=110.0)
    assert long.code == "I" and long.margin_min >= DIVERT_MARGIN_MIN
    short = _assess(type_="F5E", fuel=60.0)
    assert short.code == "A" and short.margin_min < DIVERT_MARGIN_MIN
    assert _assess(kind="TRANSIT").code == "A"
    assert _assess(kind="TEST").code == "A"
    assert set(long.breakdown) == {"fuel_min", "to_moa_min", "mission_min", "rtb_min", "reserve_min"}
    unplaced = assess(kind="MOA", aircraft_type="F15K", fuel_min=110.0, location=None, moa_entry=MOA,
                      mission_remaining_s=2400.0, home=BASE)
    assert (unplaced.code, unplaced.reason) == ("A", "no position reported")   # never the aircraft (phase 0-3e)


def _session():
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    return engine, ops


def _first_airborne(engine, ops):
    while True:
        step = engine.tick()
        for sortie in ops.sorties.values():
            if sortie.airborne_time is not None and not sortie.initial_moa_occupant:
                return sortie, step


def test_trainee_sortie_waits_for_the_cdcm_and_is_overdue() -> None:
    engine, ops = _session()
    sortie, _ = _first_airborne(engine, ops)
    assert ops.cdcm_responsible(sortie) == "WAO1"
    assert sortie.cdcm_expected in ("I", "A") and ops.identity_of(sortie.aircraft_id) == "F"
    kinds = []
    while engine.time < sortie.airborne_time + CDCM_DUE_S + 2:
        kinds += [e.kind for e in engine.tick().events]
    assert EventKind.CDCM_OVERDUE in kinds and ops.identity_of(sortie.aircraft_id) == "F"
    before = engine.scoring_engine.score
    engine.submit_command(SetIdentityCommand(aircraft_id=sortie.aircraft_id, code=sortie.cdcm_expected, issuer="WAO1"))
    step = engine.tick()
    cdcm = next(e for e in step.events if getattr(e, "kind", None) == EventKind.CDCM)
    assert cdcm.data["correct"] and cdcm.data["first"] and cdcm.data["responsible"] == "WAO1"
    assert sortie.cdcm_code == sortie.cdcm_expected and sortie.cdcm_by == "WAO1"
    assert step.score_result.breakdown["cdcm"] > 0 and "cdcm_late" in step.score_result.breakdown
    assert engine.scoring_engine.score != before


def test_wrong_cdcm_is_penalised() -> None:
    engine, ops = _session()
    sortie, _ = _first_airborne(engine, ops)
    wrong = "A" if sortie.cdcm_expected == "I" else "I"
    engine.submit_command(SetIdentityCommand(aircraft_id=sortie.aircraft_id, code=wrong, issuer="WAO1"))
    step = engine.tick()
    assert step.score_result.breakdown["cdcm"] < 0


def test_simulated_wao_does_its_cdcm() -> None:
    engine, ops = _session()
    ops.trainee_position = "WAO2"           # WAO1 sorties now belong to a simulated WAO
    engine.simulator.operations.trainee_position = "WAO2"      # the session's setting, on both sides
    sortie, _ = _first_airborne(engine, ops)
    while engine.time < sortie.airborne_time + SIM_CDCM_DELAY_S + 1:
        engine.tick()
    assert ops.identity_of(sortie.aircraft_id) == sortie.cdcm_expected
    assert sortie.cdcm_by == "WAO1"


def test_ai_does_the_cdcm_right_after_airborne() -> None:
    cfg = WAOSessionConfig(position="WAO6", difficulty="SURGE", start_clock_s=9 * H, duration_s=2400, seed=2)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO6")])
    cdcm, decided = [], []
    while not engine.is_finished():
        for e in engine.tick().events:
            if getattr(e, "kind", None) == EventKind.CDCM:
                cdcm.append(e)
            elif getattr(e, "kind", None) == EventKind.DECISION_MADE and e.data["objective"] == "CDCM":
                decided.append(e)
    own = [e for e in cdcm if e.data["responsible"] == "WAO6"]
    assert own and all(e.data["correct"] for e in own)
    assert all(e.data["delay_s"] <= 10 for e in own)
    assert {e.data["code"] for e in own} == {"I", "A"}
    assert len(decided) == len(own)
    assert all(d.data["rationale"].startswith("CDCM ") and len(d.data["candidates"]) == 2 for d in decided)


def test_commit_only_for_divert_capable_assets() -> None:
    engine, ops = _session()
    sortie, _ = _first_airborne(engine, ops)
    asset = sortie.aircraft_id
    target = next(a.id for a in engine.world.aircraft() if a.id != asset)
    engine.submit_command(SetIdentityCommand(aircraft_id=asset, code="A", issuer="WAO1"))
    engine.submit_command(CommitCommand(aircraft_id=asset, target_id=target, issuer="WAO1"))
    step = engine.tick()
    assert any(getattr(e, "kind", None) == EventKind.COMMAND_REJECTED for e in step.events)
    engine.submit_command(SetIdentityCommand(aircraft_id=asset, code="I", issuer="WAO1"))
    engine.submit_command(CommitCommand(aircraft_id=asset, target_id=target, issuer="WAO1"))
    step = engine.tick()
    commit = next(e for e in step.events if getattr(e, "kind", None) == EventKind.COMMIT_ASSIGNED)
    assert commit.data["target_callsign"] == ops.callsign_for(target)
    assert ops.track_info(engine.world.get_entity(asset)).commit_target == ops.callsign_for(target)
    # someone else's position may not commit it
    engine.submit_command(CancelCommitCommand(aircraft_id=asset, issuer="WAO3"))
    step = engine.tick()
    assert any(getattr(e, "kind", None) == EventKind.COMMAND_REJECTED for e in step.events)
    # CDCM back to A cancels the commit
    engine.submit_command(SetIdentityCommand(aircraft_id=asset, code="A", issuer="WAO1"))
    step = engine.tick()
    cancelled = next(e for e in step.events if getattr(e, "kind", None) == EventKind.COMMIT_CANCELLED)
    assert cancelled.data["reason"] == "CDCM" and asset not in ops.commits


def test_commit_recorded_as_relationship_and_replayed(tmp_path) -> None:
    path = tmp_path / "commit.jsonl"
    state = {}

    def script(engine):
        ops = engine.world.operations
        if "done" in state:
            return
        for sortie in ops.sorties.values():
            if sortie.airborne_time is not None and not sortie.initial_moa_occupant \
                    and engine.world.has_entity(sortie.aircraft_id):
                target = next((a.id for a in engine.world.aircraft() if a.id != sortie.aircraft_id), None)
                if target is None:
                    return
                engine.submit_command(SetIdentityCommand(aircraft_id=sortie.aircraft_id, code="I", issuer="WAO1"))
                engine.submit_command(CommitCommand(aircraft_id=sortie.aircraft_id, target_id=target, issuer="WAO1"))
                state["done"] = (sortie.callsign, ops.callsign_for(target))
                return

    engine = record(path, WAOScenario(seed=7), ai=False, until=700.0, script=script)
    callsign, target = state["done"]
    graph = engine.world.relationships
    graph.update(engine)
    rel = graph.find(subject=f"Flight:{callsign}", predicate="committedTo")
    assert rel and rel[0].object in (f"Flight:{target}",) + tuple(
        f"Aircraft:{a.id}" for a in engine.world.aircraft())
    log = events(path)
    assert any(e["kind"] == "COMMIT_ASSIGNED" for e in log)
    assert any(e["kind"] == "CDCM" for e in log)
    checkpoint = [json.loads(line) for line in open(path) if '"type": "checkpoint"' in line][-1]
    assert checkpoint["operations"]["commits"] == {callsign: target}
    report = ReplaySession(str(path)).verify()
    assert report.ok, report
