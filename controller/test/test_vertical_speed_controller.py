from uuid import uuid4

from commands.vertical_speed_command import VerticalSpeedCommand
from controller.vertical_speed_controller import VerticalSpeedController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_vertical_speed_controller_creates_vertical_speed_command() -> None:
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


def test_vertical_speed_controller_does_not_command_at_target() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                vertical_speed=1000.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_vertical_speed_controller_ignores_error_within_tolerance() -> None:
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


def test_vertical_speed_controller_accepts_error_above_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                vertical_speed=800.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, VerticalSpeedCommand)
    assert command.aircraft_id == aircraft_id
    assert command.vertical_speed == 1000.0


def test_vertical_speed_controller_ignores_error_equal_to_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                vertical_speed=900.0,
            ),
        },
    )

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_vertical_speed_controller_creates_commands_for_all_aircraft() -> None:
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

    first_command = commands[0]
    second_command = commands[1]

    assert first_command.aircraft_id == first_id
    assert first_command.vertical_speed == 1000.0

    assert second_command.aircraft_id == second_id
    assert second_command.vertical_speed == 1000.0


def test_vertical_speed_controller_only_controls_assigned_aircraft() -> None:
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
        controlled_aircraft_ids={first_id},
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, VerticalSpeedCommand)
    assert command.aircraft_id == first_id
    assert command.vertical_speed == 1000.0


def test_vertical_speed_controller_does_not_modify_observation() -> None:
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

    controller.decide(observation)

    assert (
        observation.aircraft_states[aircraft_id].vertical_speed
        == 500.0
    )