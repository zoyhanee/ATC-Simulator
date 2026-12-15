"""
What the agent sends (phase 0-5a): its commands as the core's own codec
writes them, its decision as the core reads it back, one ControlInput
per decision; and the agent process loads nothing of the engine.
"""

import subprocess
import sys
from pathlib import Path

from agent.control import contract_command, control_inputs, decision_message
from agent.observation import flight_id
from bus import v1
from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand,
    CancelCommitCommand,
    CommitCommand,
    OfferHandoffCommand,
    ReassignMOACommand,
)
from commands.navigation_commands import (
    DirectToCommand,
    HoldCommand,
    ResumeNavigationCommand,
)
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from commands.vertical_speed_command import VerticalSpeedCommand
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from runtime.control_boundary import CommandCodec, decision_of
from runtime.decision import Candidate, Decision

ROOT = Path(__file__).resolve().parents[2]
FIX = Waypoint(identifier="M1-HL", location=Location(36.5, 127.1, 15000.0))
A, B = flight_id("FALCON A"), flight_id("TIGER B")
NAMES = {A: "FALCON A", B: "TIGER B"}


class _Labels:
    def label(self, aircraft_id):
        return NAMES[aircraft_id]

    def resolve(self, label):
        return flight_id(label)


def _commands():
    return [
        HeadingCommand(A, 270.0, "L", issuer="WAO1"),
        AltitudeCommand(A, 21000.0, issuer="WAO1"),
        SpeedCommand(A, None, issuer="WAO1", mach=0.8),
        SpeedCommand(A, 320.0, issuer="WAO1"),
        ResumeCruiseCommand(A, issuer="WAO1"),
        VerticalSpeedCommand(A, -1500.0, issuer="WAO1"),
        DirectToCommand(A, FIX, issuer="WAO1"),
        HoldCommand(A, FIX, 90.0, 120.0, False, 250.0, issuer="WAO1"),
        ResumeNavigationCommand(A, issuer="WAO1"),
        AcceptHandoffCommand(A, issuer="WAO1"),
        OfferHandoffCommand(A, "WAO2", issuer="WAO1"),
        ReassignMOACommand(A, "MOA 18", "occupied", 600.0, issuer="WAO1"),
        CommitCommand(A, B, issuer="WAO1"),
        CancelCommitCommand(A, issuer="WAO1"),
        SetIdentityCommand(A, "I", issuer="WAO1"),
    ]


def test_every_command_is_written_as_the_core_writes_it():
    codec = CommandCodec(_Labels())
    for command in _commands():
        assert contract_command(command, NAMES.__getitem__) == codec.command(command), type(command).__name__


def _decision(decision_id="WAO1-AI-10-1"):
    return Decision(
        decision_id=decision_id, decision_maker="RuleBasedWAO@WAO1", target="FALCON A", objective="SEPARATION",
        rationale="STCA with TIGER B: 2 000 ft away -> FL230", observation_id="10:WAO1",
        candidates=[Candidate("CLIMB FL230", True), Candidate("DESCEND FL190", False, 3.5, "below the floor")],
        selected=["Altitude(altitude=23000.0)"], confidence=0.75,
        situation={"other": "TIGER B", "other_level_ft": 21000.0, "time_to_los_s": 84.2}, tick=10, time=10.0,
    )


def test_the_core_reads_the_decision_back_as_it_was():
    decision = _decision()
    assert decision_of(decision_message(decision), 10, 10.0).to_data() == decision.to_data()


def test_one_input_per_decision_with_its_commands():
    first, second = _decision("WAO1-AI-10-1"), _decision("WAO1-AI-10-2")
    climb = AltitudeCommand(A, 23000.0, issuer="WAO1")
    climb.decision_id = first.decision_id
    accept = AcceptHandoffCommand(B, issuer="WAO1")
    accept.decision_id = second.decision_id
    ids = iter(["WAO1:AI:1", "WAO1:AI:2"])
    inputs = control_inputs([first, second], [climb, accept], NAMES.__getitem__, "WAO1", "RuleBasedWAO",
                            v1.Stamp(tick=10, time_s=10.0), lambda: next(ids))
    assert [i.input_id for i in inputs] == ["WAO1:AI:1", "WAO1:AI:2"]
    assert [[c.callsign for c in i.commands] for i in inputs] == [["FALCON A"], ["TIGER B"]]
    assert [i.decision_ref for i in inputs] == [first.decision_id, second.decision_id]
    assert all(i.origin == v1.Origin.ORIGIN_AI and i.agent == "RuleBasedWAO" and i.issuer == "WAO1" for i in inputs)
    decoded = CommandCodec(_Labels()).decode(inputs[0])
    assert [(type(c).__name__, c.aircraft_id, c.altitude, c.decision_id, c.origin) for c in decoded] == [
        ("AltitudeCommand", A, 23000.0, first.decision_id, "RuleBasedWAO")]


def test_the_agent_loads_nothing_of_the_engine():
    """The agent's modules and its program bring in no engine, core, simulator host, scenario or traffic."""
    code = (
        "import sys; import agent.runner; import agent.__main__; "
        "print('\\n'.join(sorted(sys.modules)))"
    )
    loaded = set(subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                                check=True).stdout.split())
    forbidden = ("runtime.simulation_engine", "runtime.core_engine", "runtime.control_boundary",
                 "operations.operations", "operations.flight_data", "core", "scenario", "traffic", "sim.host",
                 "sim.cli", "sim.engine", "recording", "replay", "ui")
    assert not [m for m in loaded if any(m == f or m.startswith(f + ".") for f in forbidden)]
