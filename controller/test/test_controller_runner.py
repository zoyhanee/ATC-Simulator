from uuid import uuid4

from commands.heading_command import HeadingCommand
from commands.command_queue import CommandQueue
from controller.heading_controller import HeadingController
from controller.controller_runner import ControllerRunner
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
        controller=controller,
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
        controller=controller,
        command_queue=command_queue,
    )

    runner.run(observation)

    first = command_queue.pop()
    second = command_queue.pop()

    assert first.aircraft_id == first_id
    assert second.aircraft_id == second_id
    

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
        controller=controller,
        command_queue=command_queue,
    )

    runner.run(observation)

    assert command_queue.empty()
    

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
        controller=controller,
        command_queue=command_queue,
    )

    runner.run(observation)

    assert command_queue.empty()