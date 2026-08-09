from uuid import uuid4

from commands.speed_command import SpeedCommand
from controller.speed_controller import SpeedController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_speed_controller_returns_command_when_speed_differs() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                ground_speed=200.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, SpeedCommand)
    assert command.aircraft_id == aircraft_id
    assert command.ground_speed == 250.0


def test_speed_controller_returns_no_command_within_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                ground_speed=245.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
        tolerance=10.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_speed_controller_controls_multiple_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(
                ground_speed=200.0,
            ),
            second_id: AircraftState(
                ground_speed=300.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 2

    assert commands[0].aircraft_id == first_id
    assert commands[0].ground_speed == 250.0

    assert commands[1].aircraft_id == second_id
    assert commands[1].ground_speed == 250.0


def test_speed_controller_does_not_modify_observation() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        ground_speed=200.0,
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    controller = SpeedController(
        target_speed=250.0,
    )

    controller.decide(observation)

    assert (
        observation.aircraft_states[aircraft_id].ground_speed
        == 200.0
    )