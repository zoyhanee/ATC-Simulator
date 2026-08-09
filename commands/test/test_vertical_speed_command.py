from uuid import uuid4

import pytest

from commands.vertical_speed_command import VerticalSpeedCommand
from knowledge.aircraft import Aircraft
from runtime.world import World


def test_vertical_speed_command_executes() -> None:
    world = World()

    aircraft = Aircraft()
    world.add_entity(aircraft)

    command = VerticalSpeedCommand(
        aircraft_id=aircraft.id,
        vertical_speed=1000.0,
    )

    command.execute(world)

    assert aircraft.state.vertical_speed == 1000.0


def test_vertical_speed_command_allows_negative_speed() -> None:
    world = World()

    aircraft = Aircraft()
    world.add_entity(aircraft)

    command = VerticalSpeedCommand(
        aircraft_id=aircraft.id,
        vertical_speed=-1000.0,
    )

    command.validate(world)
    command.execute(world)

    assert aircraft.state.vertical_speed == -1000.0


def test_vertical_speed_command_rejects_missing_aircraft() -> None:
    world = World()

    command = VerticalSpeedCommand(
        aircraft_id=uuid4(),
        vertical_speed=1000.0,
    )

    with pytest.raises(ValueError, match="Aircraft does not exist"):
        command.validate(world)