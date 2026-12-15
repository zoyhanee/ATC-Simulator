"""
Control boundary (runtime.control_boundary, phase 0-2 slice B): commands
reach the core as ControlInput messages; cleared flight commands reach the
simulator's pseudo-pilot as ClearanceIssued; the core answers ControlResult.
"""

from dataclasses import dataclass
from uuid import UUID

from bus import InProcessBus, topics, v1
from commands.altitude_command import AltitudeCommand
from commands.base_command import BaseCommand
from commands.heading_command import HeadingCommand
from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand, CancelCommitCommand, CommitCommand, OfferHandoffCommand, ReassignMOACommand,
)
from commands.navigation_commands import DirectToCommand, HoldCommand, ResumeNavigationCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from commands.vertical_speed_command import VerticalSpeedCommand
from knowledge.aircraft import Aircraft
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from runtime.control_boundary import AircraftLabels, CommandCodec
from runtime.simulation_engine import SimulationEngine
from runtime.world import World

FIX = Waypoint(identifier="M10-EN", location=Location(36.123456789, 128.987654321, 0.0))


def world_with(*callsigns: str) -> tuple[World, list[Aircraft]]:
    world = World()
    aircraft = [Aircraft(callsign=c) for c in callsigns]
    for a in aircraft:
        world.add_entity(a)
    return world, aircraft


def every_command(a: UUID, target: UUID) -> list[BaseCommand]:
    return [
        HeadingCommand(aircraft_id=a, heading=271.5, turn_direction="L", issuer="WAO1"),
        HeadingCommand(aircraft_id=a, heading=90.0, issuer="WAO1"),
        AltitudeCommand(aircraft_id=a, altitude=24_000.0, issuer="WAO1"),
        SpeedCommand(aircraft_id=a, ground_speed=420.0, issuer="WAO1"),
        SpeedCommand(aircraft_id=a, mach=0.85, issuer="WAO1"),
        ResumeCruiseCommand(aircraft_id=a, issuer="WAO1"),
        VerticalSpeedCommand(aircraft_id=a, vertical_speed=-1500.0, issuer="WAO1"),
        DirectToCommand(aircraft_id=a, fix=FIX, issuer="WAO1"),
        HoldCommand(aircraft_id=a, fix=FIX, issuer="WAO1"),
        HoldCommand(aircraft_id=a, fix=FIX, inbound_course=95.0, leg_seconds=90.0, right_turns=False, speed=300.0,
                    issuer="WAO1"),
        ResumeNavigationCommand(aircraft_id=a, issuer="WAO1"),
        AcceptHandoffCommand(aircraft_id=a, issuer="WAO1"),
        OfferHandoffCommand(aircraft_id=a, to_position="WC-MOA10", issuer="WAO1"),
        ReassignMOACommand(aircraft_id=a, moa_id="MOA 19H", reason="expected wait 1500s exceeds 600s",
                           expected_wait_s=1500.0, issuer="WAO1"),
        CommitCommand(aircraft_id=a, target_id=target, issuer="WAO1"),
        CancelCommitCommand(aircraft_id=a, issuer="WAO1"),
        SetIdentityCommand(aircraft_id=target, code="H", issuer="WAO1"),
        SetIdentityCommand(aircraft_id=target, code="AUTO", issuer=None),
    ]


def test_every_command_type_survives_the_message_contract() -> None:
    world, (falcon, kal) = world_with("FALCON A", "KAL123")
    codec = CommandCodec(AircraftLabels(world))
    commands = every_command(falcon.id, kal.id)
    assert {type(c).__name__ for c in commands} >= {
        "HeadingCommand", "AltitudeCommand", "SpeedCommand", "ResumeCruiseCommand", "VerticalSpeedCommand",
        "DirectToCommand", "HoldCommand", "ResumeNavigationCommand", "AcceptHandoffCommand", "OfferHandoffCommand",
        "ReassignMOACommand", "CommitCommand", "CancelCommitCommand", "SetIdentityCommand",
    }
    for i, command in enumerate(commands):
        command.origin = "RuleBasedWAO"
        command.decision_id = f"WAO1-AI-12-{i}"
        message = codec.control_input(command, v1.Stamp(tick=12, time_s=12.0), f"12.i{i}")
        (back,) = codec.decode(v1.ControlInput.deserialize(message.serialize()))
        assert type(back) is type(command)
        assert back.aircraft_id == command.aircraft_id
        assert back.parameters() == command.parameters(), type(command).__name__
        assert (back.issuer, back.origin, back.decision_id) == (command.issuer, "RuleBasedWAO", f"WAO1-AI-12-{i}")


def test_aircraft_without_callsign_are_named_by_their_id() -> None:
    world, (anonymous,) = world_with("")
    labels = AircraftLabels(world)
    assert labels.label(anonymous.id) == str(anonymous.id)[:8]
    assert labels.resolve(labels.label(anonymous.id)) == anonymous.id
    gone = UUID(int=7)
    assert labels.resolve(labels.label(gone)) != gone and not world.has_entity(labels.resolve(labels.label(gone)))


def engine_with_aircraft() -> tuple[SimulationEngine, Aircraft, dict]:
    world, (aircraft,) = world_with("FALCON A")
    bus = InProcessBus()
    readers = {t: bus.reader(t) for t in (topics.CONTROL_INPUT, topics.CLEARANCE, topics.CONTROL_RESULT)}
    engine = SimulationEngine(world, bus=bus)
    engine.command_processor.authority.grant(aircraft.id)
    return engine, aircraft, readers


def test_flight_clearance_goes_to_the_pseudo_pilot_and_the_core_answers() -> None:
    engine, aircraft, readers = engine_with_aircraft()
    command = HeadingCommand(aircraft_id=aircraft.id, heading=270.0, issuer="WAO1")
    engine.submit_command(command)
    result = engine.tick()

    assert aircraft.state.target_heading == 270.0
    assert result.command_results[0].command is command        # results name the submitted object
    assert command.command_id == "1.c1"
    (sent,) = readers[topics.CONTROL_INPUT].take()
    assert sent.issuer == "WAO1" and sent.commands[0].callsign == "FALCON A"
    (clearance,) = readers[topics.CLEARANCE].take()
    assert clearance.command_id == "1.c1" and clearance.command.body.heading.heading_deg == 270.0
    (answer,) = readers[topics.CONTROL_RESULT].take()
    assert answer.input_id == sent.input_id
    assert answer.outcomes[0].status == v1.CommandStatus.CS_ACKNOWLEDGED
    assert engine.control.stats["messages"] == 1


def test_rejected_command_is_not_flown_and_the_reason_is_returned() -> None:
    engine, aircraft, readers = engine_with_aircraft()
    engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=360.0, issuer="WAO1"))
    result = engine.tick()

    assert result.command_results[0].success is False
    assert aircraft.state.target_heading is None
    assert readers[topics.CLEARANCE].take() == []
    (answer,) = readers[topics.CONTROL_RESULT].take()
    assert answer.outcomes[0].status == v1.CommandStatus.CS_REJECTED
    assert "range" in answer.outcomes[0].reason


@dataclass(slots=True)
class LegacyNudge(BaseCommand):
    aircraft_id: UUID
    issuer: str | None = None

    def validate(self, world) -> None:
        self.require_aircraft(world)

    def execute(self, world) -> None:
        self.get_aircraft(world).state.target_altitude = 1234.0


def test_commands_the_contract_cannot_carry_are_rejected() -> None:
    """Phase 0-6b1 (T10): a command outside the contract never bypasses it to touch the aircraft."""
    engine, aircraft, readers = engine_with_aircraft()
    before = (aircraft.state.target_altitude, aircraft.state.target_heading)
    engine.submit_command(LegacyNudge(aircraft_id=aircraft.id))
    engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=10.0, issuer="A-POSITION-NAME-LONGER-THAN-24"))
    result = engine.tick()

    assert [r.success for r in result.command_results] == [False, False]
    assert result.command_results[0].error == "outside the command contract"
    assert result.command_results[1].error.startswith("not encodable")
    assert (aircraft.state.target_altitude, aircraft.state.target_heading) == before
    assert engine.control.stats["outside"] == 1 and engine.control.stats["unencodable"] == 1
    rejected = [e for e in result.events if str(getattr(e.kind, "name", e.kind)) == "COMMAND_REJECTED"]
    assert len(rejected) == 2
    assert readers[topics.CONTROL_INPUT].take() == [] and readers[topics.CONTROL_RESULT].take() == []


def test_a_turn_direction_outside_the_contract_keeps_the_commands_own_reason() -> None:
    engine, aircraft, _readers = engine_with_aircraft()
    engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=10.0, turn_direction="left"))
    result = engine.tick()
    assert [r.success for r in result.command_results] == [False]
    assert result.command_results[0].error == "Turn direction must be 'L', 'R' or None."
    assert engine.control.stats["outside"] == 0

