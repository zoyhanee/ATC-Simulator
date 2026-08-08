import pytest

from commands.speed_command import SpeedCommand
from knowledge.aircraft import Aircraft
from runtime.world import World


def test_speed_command_updates_ground_speed() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = SpeedCommand(
        aircraft_id=aircraft.id,
        ground_speed=250.0,
    )

    command.validate(world)
    command.execute(world)

    assert aircraft.state.ground_speed == 250.0


def test_speed_command_rejects_negative_speed() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = SpeedCommand(
        aircraft_id=aircraft.id,
        ground_speed=-1.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)


def test_speed_command_rejects_unknown_aircraft() -> None:
    from uuid import uuid4

    world = World()

    command = SpeedCommand(
        aircraft_id=uuid4(),
        ground_speed=250.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)