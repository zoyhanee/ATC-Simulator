from uuid import uuid4

from commands.vertical_speed_command import VerticalSpeedCommand
from controller.vertical_speed_controller import VerticalSpeedController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_vertical_speed_controller_returns_command_when_speed_differs() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                vertical_speed=500.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, VerticalSpeedCommand)
    assert command.aircraft_id == aircraft_id
    assert command.vertical_speed == 1000.0


def test_vertical_speed_controller_returns_no_command_within_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                vertical_speed=950.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_vertical_speed_controller_controls_multiple_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(
                vertical_speed=500.0,
            ),
            second_id: AircraftState(
                vertical_speed=-500.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 2

    assert commands[0].aircraft_id == first_id
    assert commands[0].vertical_speed == 1000.0

    assert commands[1].aircraft_id == second_id
    assert commands[1].vertical_speed == 1000.0


def test_vertical_speed_controller_does_not_modify_observation() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        vertical_speed=500.0,
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    controller.decide(observation)

    assert (
        observation.aircraft_states[aircraft_id].vertical_speed
        == 500.0
    )