from uuid import uuid4

from commands.altitude_command import AltitudeCommand
from controller.altitude_controller import AltitudeController
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.observation import Observation


def test_altitude_controller_returns_command_when_altitude_differs() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        location=Location(
            altitude=10000.0,
        ),
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, AltitudeCommand)
    assert command.aircraft_id == aircraft_id
    assert command.altitude == 12000.0


def test_altitude_controller_returns_no_command_within_tolerance() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        location=Location(
            altitude=11950.0,
        ),
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_altitude_controller_controls_multiple_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    first_state = AircraftState(
        location=Location(
            altitude=10000.0,
        ),
    )

    second_state = AircraftState(
        location=Location(
            altitude=14000.0,
        ),
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: first_state,
            second_id: second_state,
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 2

    assert commands[0].aircraft_id == first_id
    assert commands[0].altitude == 12000.0

    assert commands[1].aircraft_id == second_id
    assert commands[1].altitude == 12000.0


def test_altitude_controller_does_not_modify_observation() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        location=Location(
            altitude=10000.0,
        ),
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    controller.decide(observation)

    assert (
        observation.aircraft_states[aircraft_id]
        .location.altitude
        == 10000.0
    )