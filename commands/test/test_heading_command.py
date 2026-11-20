import pytest
from uuid import uuid4

from knowledge.aircraft import Aircraft
from runtime.world import World
from commands.heading_command import HeadingCommand


def test_heading_command_updates_aircraft_heading() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    command.execute(world)

    assert aircraft.state.target_heading == 270.0
    
    
def test_heading_command_ignores_unknown_aircraft() -> None:
    world = World()

    command = HeadingCommand(
        aircraft_id=uuid4(),
        heading=270.0,
    )

    command.execute(world)
    

def test_heading_command_rejects_negative_heading() -> None:
    world = World()
    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=-1.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)


def test_heading_command_rejects_heading_at_360() -> None:
    world = World()
    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=360.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)