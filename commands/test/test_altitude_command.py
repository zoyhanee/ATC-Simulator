import pytest

from commands.altitude_command import AltitudeCommand
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.world import World


def test_altitude_command_updates_aircraft_altitude() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = AltitudeCommand(
        aircraft_id=aircraft.id,
        altitude=8000.0,
    )

    command.validate(world)
    command.execute(world)

    # Commands set the cleared level; dynamics fly the aircraft there.
    assert aircraft.state.target_altitude == 8000.0
    assert aircraft.state.location.altitude == 0.0


def test_altitude_command_preserves_horizontal_position() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.5,
                longitude=127.0,
                altitude=0.0,
            ),
        ),
    )

    world.add_entity(aircraft)

    command = AltitudeCommand(
        aircraft_id=aircraft.id,
        altitude=8000.0,
    )

    command.validate(world)
    command.execute(world)

    assert aircraft.state.location.latitude == 37.5
    assert aircraft.state.location.longitude == 127.0
    assert aircraft.state.target_altitude == 8000.0


def test_altitude_command_rejects_negative_altitude() -> None:
    world = World()

    aircraft = Aircraft()

    world.add_entity(aircraft)

    command = AltitudeCommand(
        aircraft_id=aircraft.id,
        altitude=-100.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)


def test_altitude_command_rejects_unknown_aircraft() -> None:
    from uuid import uuid4

    world = World()

    command = AltitudeCommand(
        aircraft_id=uuid4(),
        altitude=8000.0,
    )

    with pytest.raises(ValueError):
        command.validate(world)