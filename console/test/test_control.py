"""
The console's inputs (phase 0-4c): commands by callsign and the
trainee's decision go as one ControlInput on the bus; the core takes it
at its next tick, records the decision, handles the commands and
answers with one ControlResult.
"""

import json
from uuid import uuid4

import pytest

from bus import topics, v1
from console import control
from console.control import ConsoleControl
from console.picture import ConsolePicture
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from runtime.control_boundary import CommandCodec
from runtime.decision import summarize
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario

K = v1.CommandKind
FIX = Waypoint(identifier="M1-HL", location=Location(36.5, 127.1, 0.0))


def session(seed=3):
    config = WAOSessionConfig(position="WAO1", seed=seed)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config, live_traffic=None))
    picture = ConsolePicture(engine.bus)
    picture.update()
    return engine, picture, ConsoleControl(engine.bus, picture, "WAO1")


def offered(engine, picture, position="WAO1"):
    """Run until a flight is offered to the position (no AI: the trainee's), with radar contact."""
    for _ in range(2000):
        engine.tick()
        picture.update()
        strip = next((s for s in picture.strips.values()
                      if s.offered_to == position and picture.track_of(s.callsign) is not None), None)
        if strip is not None:
            return strip.callsign
    raise AssertionError("no flight offered")


@pytest.fixture
def started():
    engine, picture, console = session()
    callsign = offered(engine, picture)
    results = engine.bus.reader(topics.CONTROL_RESULT)
    results.take()
    return engine, picture, console, callsign, results


def test_an_accept_goes_as_a_control_input_with_its_decision(started) -> None:
    engine, picture, console, callsign, results = started
    seen = engine.last_observation.observation_id
    input_id = console.send([control.accept_handoff(callsign)])
    result = engine.tick()
    picture.update()
    decision = next(e for e in result.events if e.kind == "DECISION_MADE")
    assert decision.source == "HUMAN@WAO1" and decision.target == callsign
    assert decision.data["objective"] == "ACCEPT_HANDOFF"
    assert decision.data["observation_id"] == seen               # the core's view the trainee decided on
    command = next(e for e in result.events if e.kind == "COMMAND_EXECUTED")
    assert command.cause == decision.id and command.data["origin"] == "HUMAN"
    (answer,) = results.take()
    assert answer.input_id == input_id and answer.issuer == "WAO1"
    assert answer.decision_event_id == str(decision.id)
    assert [(o.callsign, o.status) for o in answer.outcomes] == [(callsign, v1.CommandStatus.CS_ACKNOWLEDGED)]
    assert picture.strip_of(callsign).owner == "WAO1"


def test_a_reassignment_is_one_decision_and_three_commands(started) -> None:
    engine, picture, console, callsign, results = started
    console.send([control.accept_handoff(callsign)])
    engine.tick()
    picture.update()
    results.take()
    moa = next(m for m in engine.world.operations.airspace.moas.values()
               if m.identifier != picture.strip_of(callsign).assigned_moa)
    console.send([
        control.reassign_moa(callsign, moa.identifier, reason="trainee decision"),
        control.direct_to(callsign, moa.entry),
        control.altitude(callsign, 18000.0),
    ])
    result = engine.tick()
    decisions = [e for e in result.events if e.kind == "DECISION_MADE" and e.source == "HUMAN@WAO1"]
    commands = [e for e in result.events if e.kind == "COMMAND_EXECUTED" and e.data.get("origin") == "HUMAN"]
    assert len(decisions) == 1 and decisions[0].data["objective"] == "MOA_REASSIGNMENT"
    assert [c.data["command"] for c in commands] == ["ReassignMOACommand", "DirectToCommand", "AltitudeCommand"]
    assert all(c.cause == decisions[0].id for c in commands)
    (answer,) = results.take()
    assert [o.kind for o in answer.outcomes] == [K.CMD_REASSIGN_MOA, K.CMD_DIRECT_TO, K.CMD_ALTITUDE]


def test_a_command_to_an_unknown_flight_is_answered_rejected(started) -> None:
    engine, _, console, _, results = started
    console.send([control.heading("NOSUCH99", 90.0)])
    result = engine.tick()
    assert any(e.kind == "COMMAND_REJECTED" for e in result.events)
    (answer,) = results.take()
    assert answer.outcomes[0].status == v1.CommandStatus.CS_REJECTED and answer.outcomes[0].reason


def test_the_decision_is_built_from_the_picture(started) -> None:
    _, picture, _, callsign, _ = started
    decision = control.human_decision(picture, "WAO1", [control.heading(callsign, 270.0, "L")], "WAO1-HUMAN-1-1",
                                      rationale=f"{callsign}, TURN LEFT HEADING 270")
    assert decision.objective == v1.Objective.OBJ_VECTOR and decision.decision_maker == "HUMAN@WAO1"
    assert decision.selected == ["Heading(heading=270.0, turn_direction=L)"]
    situation = json.loads(decision.situation_json)
    assert situation["assigned_moa"] == picture.strip_of(callsign).assigned_moa
    # identity I / A of a military flight is its CDCM
    cdcm = control.human_decision(picture, "WAO1", [control.set_identity(callsign, "I")], "x")
    assert cdcm.objective == v1.Objective.OBJ_CDCM


def test_an_outside_input_that_comes_during_a_tick_waits_for_the_next(started) -> None:
    engine, _, console, callsign, _ = started
    console.send([control.accept_handoff(callsign)])
    boundary = engine.core.control
    from commands.heading_command import HeadingCommand
    aircraft_id = engine.world.operations.flight_id_of(callsign)
    queued = HeadingCommand(aircraft_id=aircraft_id, heading=90.0, issuer="WAO1")
    decoded = boundary.receive(queued)                  # the core's own input comes back, the console's waits
    assert decoded is not queued and boundary.stats["unencodable"] == 0
    (external,) = boundary.intake()
    assert external.commands[0].__class__.__name__ == "AcceptHandoffCommand"


class _Labels:
    def __init__(self):
        self.ids = {}

    def resolve(self, label):
        return self.ids.setdefault(label, uuid4())

    def label(self, aircraft_id):
        return next(k for k, v in self.ids.items() if v == aircraft_id)


@pytest.mark.parametrize("command", [
    control.heading("VIPER A", 270.0), control.heading("VIPER A", 90.0, "R"), control.altitude("VIPER A", 24000),
    control.speed("VIPER A", mach=0.85), control.speed("VIPER A", ground_speed_kt=450), control.resume_cruise("VIPER A"),
    control.direct_to("VIPER A", FIX), control.hold("VIPER A", FIX, inbound_course_deg=12.5, speed_kt=300.0),
    control.resume_navigation("VIPER A"), control.accept_handoff("VIPER A"), control.offer_handoff("VIPER A", "M1"),
    control.reassign_moa("VIPER A", "MOA 19H", reason="trainee decision"), control.cancel_commit("VIPER A"),
    control.set_identity("VIPER A", "I"),
])
def test_the_summary_is_the_legacy_one(command) -> None:
    """The decision's command summaries read as the core's record of the decoded command."""
    legacy = CommandCodec(_Labels()).legacy(command, "WAO1")
    assert control.summary(command) == summarize(legacy)


def test_a_commit_names_its_target_by_callsign() -> None:
    assert control.summary(control.commit("VIPER A", "BANDIT 1")) == "Commit(target_id=BANDIT 1)"


def test_a_second_input_with_the_same_id_is_rejected(started) -> None:
    engine, picture, console, callsign, results = started
    other = ConsoleControl(engine.bus, picture, "WAO1")           # a second console at the same position
    first = console.send([control.accept_handoff(callsign)])
    second = other.send([control.heading(callsign, 90.0)])
    assert first == second
    result = engine.tick()
    answers = results.take()
    assert [a.outcomes[0].status for a in answers] == [v1.CommandStatus.CS_REJECTED, v1.CommandStatus.CS_ACKNOWLEDGED] \
        or [a.outcomes[0].kind for a in answers] == [K.CMD_HEADING, K.CMD_ACCEPT_HANDOFF]
    rejected = next(a for a in answers if a.outcomes[0].kind == K.CMD_HEADING)
    assert rejected.outcomes[0].status == v1.CommandStatus.CS_REJECTED and "twice" in rejected.outcomes[0].reason
    accepted = next(a for a in answers if a.outcomes[0].kind == K.CMD_ACCEPT_HANDOFF)
    decision = next(e for e in result.events if e.kind == "DECISION_MADE")
    assert accepted.decision_event_id == str(decision.id)


def test_the_console_goes_before_the_ai(started) -> None:
    """The trainee's decision and commands come before the agents' in the tick."""
    from controller.rule_based_wao import RuleBasedWAO

    engine, picture, console, callsign, _ = started
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
    for _ in range(600):
        console.send([control.heading(callsign, 90.0)])
        result = engine.tick()
        picture.update()
        decisions = [e.source for e in result.events if e.kind == "DECISION_MADE"]
        commands = [e.data.get("origin") for e in result.events
                    if e.kind in ("COMMAND_EXECUTED", "COMMAND_REJECTED")]
        assert decisions[0] == "HUMAN@WAO1" and commands[0] == "HUMAN"
        if len(set(decisions)) > 1 and len(set(commands)) > 1:
            return
    raise AssertionError("the AI never decided in the same tick")


def test_a_hold_keeps_its_whole_summary_in_the_decision(started) -> None:
    _, picture, _, callsign, _ = started
    decision = control.human_decision(picture, "WAO1", [control.hold(callsign, FIX, 123.5, speed_kt=300.0)], "x")
    assert decision.selected == ["Hold(fix=M1-HL, inbound_course=123.5, leg_seconds=60.0, right_turns=True, speed=300.0)"]


def test_a_late_own_input_is_not_taken_as_an_outside_one(started) -> None:
    engine, _, _, _, _ = started
    boundary = engine.core.control
    boundary._own_ids.add("7.i1")                           # sent, did not come back in time
    engine.bus.publish(topics.CONTROL_INPUT, v1.ControlInput(
        stamp=v1.Stamp(tick=7, time_s=7.0), input_id="7.i1", issuer="WAO1", origin=v1.Origin.ORIGIN_AI,
        decision=[], commands=[control.heading("VIPER A", 90.0)], agent="RuleBasedWAO", decision_ref=None))
    assert boundary.intake() == []
