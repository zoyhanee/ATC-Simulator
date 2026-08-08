import pytest
from uuid import uuid4

from commands.authority import ControlAuthority
from commands.command_processor import CommandProcessor
from commands.heading_command import HeadingCommand
from knowledge.aircraft import Aircraft
from runtime.world import World
from commands.altitude_command import AltitudeCommand
from commands.speed_command import SpeedCommand


def test_process_heading_command() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    processor.process(command)

    assert aircraft.state.heading == 270.0


def test_process_unknown_aircraft() -> None:
    world = World()

    authority = ControlAuthority(
        aircraft_ids=set(),
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=uuid4(),
        heading=270.0,
    )

    with pytest.raises(ValueError):
        processor.process(command)


def test_processor_rejects_invalid_heading() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=360.0,
    )

    with pytest.raises(ValueError):
        processor.process(command)


def test_processor_rejects_unauthorized_aircraft() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids=set(),
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    with pytest.raises(PermissionError):
        processor.process(command)


def test_processor_allows_authorized_aircraft() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    processor.process(command)

    assert aircraft.state.heading == 270.0
    

def test_process_altitude_command() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = AltitudeCommand(
        aircraft_id=aircraft.id,
        altitude=8000.0,
    )

    processor.process(command)

    assert aircraft.state.location.altitude == 8000.0
    

def test_process_speed_command() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = SpeedCommand(
        aircraft_id=aircraft.id,
        ground_speed=250.0,
    )

    processor.process(command)

    assert aircraft.state.ground_speed == 250.0
    

def test_process_returns_success_result() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    result = processor.process(command)

    assert result.success is True
    assert result.command is command
    

def test_process_returns_no_error_on_success() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    authority = ControlAuthority(
        aircraft_ids={aircraft.id},
    )

    processor = CommandProcessor(
        world=world,
        authority=authority,
    )

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    result = processor.process(command)

    assert result.error is None