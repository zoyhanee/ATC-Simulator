"""
WAO console drills (TRANSIT, CONFLICT): a sortie on a flight plan, and in
the CONFLICT drill a civil flight filed on a converging course.
"""

import json

import pytest

from controller.rule_based_wao import RuleBasedWAO
from recording.session_recorder import SessionRecorder
from replay.replay_session import ReplaySession
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario


def run_drill(path, drill):
    scenario = DrillScenario(drill=drill)
    engine = SimulationEngine(world=World(), scenario=scenario)
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
    engine.recorder = SessionRecorder(
        str(path), scenario=f"DRILL-{drill}", seed=scenario.seed, position=ops.trainee_position,
        controller="TEST", metadata={"session": ops.session_config}, checkpoint_interval_s=120.0,
    )
    while not engine.is_finished():
        engine.tick()
    engine.recorder.close(engine.result())
    return engine


def events(path, kind):
    with open(path) as log:
        records = [json.loads(line) for line in log]
    return [r for r in records if r.get("type") == "event" and r["kind"] == kind]


@pytest.fixture(scope="module")
def conflict(tmp_path_factory):
    path = tmp_path_factory.mktemp("drill") / "conflict.jsonl"
    return path, run_drill(path, "CONFLICT")


def test_an_unknown_drill_is_refused() -> None:
    with pytest.raises(ValueError):
        DrillScenario(drill="ARRIVAL")


def test_a_drill_is_only_for_wao1() -> None:
    with pytest.raises(ValueError):
        DrillScenario(position="WAO3")


def test_the_transit_drill_ends_when_the_sortie_is_handed_over(tmp_path) -> None:
    path = tmp_path / "transit.jsonl"
    engine = run_drill(path, "TRANSIT")

    result = engine.result().scenario_result
    assert result.completed and result.success
    spawned = [e["data"]["callsign"] for e in events(path, "AIRCRAFT_SPAWNED")]
    assert spawned == ["FALCON01"]


def test_the_conflict_drill_files_a_converging_flight_the_ai_separates(conflict) -> None:
    path, engine = conflict

    assert engine.result().scenario_result.success
    intruders = {e["data"]["callsign"]: e["data"]["encounter_for"] for e in events(path, "AIRCRAFT_SPAWNED")
                 if e["data"].get("encounter_for")}
    assert intruders == {"ENC01": "FALCON01"}
    separations = [e["data"]["rationale"] for e in events(path, "DECISION_MADE")
                   if e["data"]["objective"] == "SEPARATION" and e["data"]["callsign"] == "FALCON01"]
    assert any("ENC01" in rationale for rationale in separations)
    assert events(path, "LOSS_OF_SEPARATION") == []


def test_a_drill_session_replays_identically(conflict) -> None:
    path, _ = conflict

    with open(path) as log:
        header = json.loads(log.readline())
    assert header["metadata"]["session"]["encounter_params"]["lead_s"] == 90.0

    report = ReplaySession(str(path)).verify()

    assert report.ok, report
    assert report.events_replayed == report.events_recorded


def test_a_retired_demo_log_cannot_be_replayed(conflict, tmp_path) -> None:
    path, _ = conflict
    lines = path.read_text().splitlines()
    header = json.loads(lines[0])
    header["scenario"] = "ARRIVAL"
    old = tmp_path / "arrival.jsonl"
    old.write_text("\n".join([json.dumps(header), *lines[1:]]) + "\n")

    with pytest.raises(ValueError, match="retired"):
        ReplaySession(str(old)).build_scenario()
