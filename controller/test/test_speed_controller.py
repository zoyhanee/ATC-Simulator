from uuid import uuid4

from commands.speed_command import SpeedCommand
from controller.speed_controller import SpeedController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_speed_controller_creates_speed_command() -> None:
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


def test_speed_controller_does_not_command_aircraft_at_target_speed() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                ground_speed=250.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_speed_controller_ignores_speed_error_within_tolerance() -> None:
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


def test_speed_controller_accepts_speed_error_above_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                ground_speed=230.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
        tolerance=10.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, SpeedCommand)
    assert command.aircraft_id == aircraft_id
    assert command.ground_speed == 250.0


def test_speed_controller_ignores_speed_error_equal_to_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                ground_speed=240.0,
            ),
        },
    )

    controller = SpeedController(
        target_speed=250.0,
        tolerance=10.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_speed_controller_creates_commands_for_all_aircraft() -> None:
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

    first_command = commands[0]
    second_command = commands[1]

    assert first_command.aircraft_id == first_id
    assert first_command.ground_speed == 250.0

    assert second_command.aircraft_id == second_id
    assert second_command.ground_speed == 250.0


def test_speed_controller_only_controls_assigned_aircraft() -> None:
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
        controlled_aircraft_ids={first_id},
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, SpeedCommand)
    assert command.aircraft_id == first_id
    assert command.ground_speed == 250.0


def test_speed_controller_does_not_modify_observation() -> None:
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

    controller.decide(observation)

    assert (
        observation.aircraft_states[aircraft_id].ground_speed
        == 200.0
    )