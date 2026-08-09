from uuid import uuid4

from commands.command_queue import CommandQueue
from commands.heading_command import HeadingCommand
from commands.speed_command import SpeedCommand
from controller.controller_runner import ControllerRunner
from controller.heading_controller import HeadingController
from controller.speed_controller import SpeedController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_runner_pushes_controller_commands_to_queue() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=90.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=270.0,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[controller],
        command_queue=command_queue,
    )

    runner.run(observation)

    assert not command_queue.empty()

    command = command_queue.pop()

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 270.0


def test_runner_pushes_all_commands_in_order() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(
                heading=90.0,
            ),
            second_id: AircraftState(
                heading=180.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=270.0,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[controller],
        command_queue=command_queue,
    )

    runner.run(observation)

    first = command_queue.pop()
    second = command_queue.pop()

    assert isinstance(first, HeadingCommand)
    assert isinstance(second, HeadingCommand)

    assert first.aircraft_id == first_id
    assert first.heading == 270.0

    assert second.aircraft_id == second_id
    assert second.heading == 270.0


def test_runner_does_not_push_when_controller_returns_no_commands() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=98.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=100.0,
        tolerance=5.0,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[controller],
        command_queue=command_queue,
    )

    runner.run(observation)

    assert command_queue.empty()


def test_runner_runs_multiple_controllers() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=90.0,
                ground_speed=200.0,
            ),
        },
    )

    heading_controller = HeadingController(
        target_heading=270.0,
    )

    speed_controller = SpeedController(
        target_speed=250.0,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[
            heading_controller,
            speed_controller,
        ],
        command_queue=command_queue,
    )

    runner.run(observation)

    assert not command_queue.empty()

    first = command_queue.pop()
    second = command_queue.pop()

    assert isinstance(first, HeadingCommand)
    assert isinstance(second, SpeedCommand)

    assert first.aircraft_id == aircraft_id
    assert first.heading == 270.0

    assert second.aircraft_id == aircraft_id
    assert second.ground_speed == 250.0

    assert command_queue.empty()
    

def test_runner_skips_disabled_controller() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=90.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=270.0,
        enabled=False,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[controller],
        command_queue=command_queue,
    )

    runner.run(observation)

    assert command_queue.empty()
    

def test_runner_runs_only_enabled_controllers() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=90.0,
                ground_speed=200.0,
            ),
        },
    )

    heading_controller = HeadingController(
        target_heading=270.0,
        enabled=True,
    )

    speed_controller = SpeedController(
        target_speed=250.0,
        enabled=False,
    )

    command_queue = CommandQueue()

    runner = ControllerRunner(
        controllers=[
            heading_controller,
            speed_controller,
        ],
        command_queue=command_queue,
    )

    runner.run(observation)

    assert not command_queue.empty()

    command = command_queue.pop()

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 270.0

    assert command_queue.empty()
