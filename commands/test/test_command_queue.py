from commands.command_queue import CommandQueue
from commands.heading_command import HeadingCommand
from knowledge.aircraft import Aircraft


def test_queue_starts_empty() -> None:
    queue = CommandQueue()

    assert queue.empty()


def test_queue_pushes_command() -> None:
    aircraft = Aircraft()

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    queue = CommandQueue()

    queue.push(command)

    assert not queue.empty()


def test_queue_pops_commands_in_order() -> None:
    aircraft = Aircraft()

    first = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=90.0,
    )

    second = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    queue = CommandQueue()

    queue.push(first)
    queue.push(second)

    assert queue.pop() is first
    assert queue.pop() is second
    assert queue.empty()