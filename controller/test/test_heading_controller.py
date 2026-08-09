from uuid import uuid4

from commands.heading_command import HeadingCommand
from controller.heading_controller import HeadingController
from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_heading_controller_creates_heading_command() -> None:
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

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 270.0
    

def test_heading_controller_creates_commands_for_all_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(heading=90.0),
            second_id: AircraftState(heading=180.0),
        },
    )

    controller = HeadingController(
        target_heading=270.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 2

    assert commands[0].aircraft_id == first_id
    assert commands[0].heading == 270.0

    assert commands[1].aircraft_id == second_id
    assert commands[1].heading == 270.0
    

def test_heading_controller_does_not_command_aircraft_at_target_heading() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=270.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=270.0,
    )

    commands = controller.decide(observation)

    assert commands == []
    

def test_heading_controller_commands_aircraft_not_at_target_heading() -> None:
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

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 270.0
    

def test_heading_controller_handles_heading_wraparound() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=359.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=10.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 10.0
    

def test_heading_controller_ignores_small_heading_error() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=97.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=100.0,
        tolerance=5.0,
    )

    commands = controller.decide(observation)

    assert commands == []
    

def test_heading_controller_accepts_error_above_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=94.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=100.0,
        tolerance=5.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, HeadingCommand)
    assert command.aircraft_id == aircraft_id
    assert command.heading == 100.0
    

def test_heading_controller_ignores_error_equal_to_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                heading=95.0,
            ),
        },
    )

    controller = HeadingController(
        target_heading=100.0,
        tolerance=5.0,
    )

    commands = controller.decide(observation)

    assert commands == []
    

def test_heading_controller_only_controls_assigned_aircraft() -> None:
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
        controlled_aircraft_ids={first_id},
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert command.aircraft_id == first_id
    assert command.heading == 270.0