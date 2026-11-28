"""
Decision records (ontology 06): every AI command comes from a recorded
decision with objective, rationale, candidates, confidence and the
observation it was made on; the decision event is the commands' cause.
"""

import json

from controller.rule_based_wao import RuleBasedWAO
from recording.session_recorder import SessionRecorder
from runtime.decision import OBJECTIVES, Decision
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario


def run(tmp_path):
    path = tmp_path / "d.jsonl"
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO1")])
    engine.recorder = SessionRecorder(str(path), scenario="WAO1-SCRIPT", seed=7, position="WAO1", controller="AI")
    while not engine.is_finished():
        engine.tick()
    engine.recorder.close(engine.result())
    return [json.loads(line) for line in open(path) if '"type": "event"' in line]


def test_every_ai_command_has_a_recorded_decision(tmp_path) -> None:
    events = run(tmp_path)
    decisions = {e["id"]: e for e in events if e["kind"] == "DECISION_MADE"}
    commands = [e for e in events if e["kind"] == "COMMAND_EXECUTED" and e["data"]["origin"] == "RuleBasedWAO"]
    assert decisions and commands
    for command in commands:
        decision = decisions[command["cause"]]
        assert command["data"]["decision"] == decision["data"]["decision_id"]
        assert decision["target"] == command["target"]
        assert decision["tick"] == command["tick"]
    for decision in decisions.values():
        data = decision["data"]
        assert data["objective"] in OBJECTIVES
        assert data["rationale"] and data["selected"]
        assert data["observation_id"] == f"{decision['tick']}:WAO1"
        assert data["decision_maker"] == "RuleBasedWAO@WAO1"
    objectives = {d["data"]["objective"] for d in decisions.values()}
    assert {"ACCEPT_HANDOFF", "TRANSIT", "HANDOFF", "MOA_REASSIGNMENT", "HOLD_FOR_MOA"} <= objectives


def test_reassignment_decision_lists_the_options(tmp_path) -> None:
    events = run(tmp_path)
    decision = next(e["data"] for e in events
                    if e["kind"] == "DECISION_MADE" and e["data"]["objective"] == "MOA_REASSIGNMENT")
    options = [c["option"] for c in decision["candidates"]]
    assert options[0].startswith("HOLD") and options[1].startswith("REASSIGN")
    assert decision["situation"]["expected_wait_s"] > decision["situation"]["threshold_s"]
    assert 0.5 <= decision["confidence"] <= 1.0
    assert decision["selected"][0].startswith("ReassignMOA(")
    roundtrip = Decision.from_data(decision)
    assert roundtrip.to_data() == decision
