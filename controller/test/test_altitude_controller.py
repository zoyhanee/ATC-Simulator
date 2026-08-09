from uuid import uuid4

from commands.altitude_command import AltitudeCommand
from controller.altitude_controller import AltitudeController
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.observation import Observation


def test_altitude_controller_creates_altitude_command() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=10000.0,
                ),
            ),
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


def test_altitude_controller_does_not_command_aircraft_at_target_altitude() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=12000.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_altitude_controller_ignores_altitude_error_within_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=11950.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_altitude_controller_accepts_altitude_error_above_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=11800.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, AltitudeCommand)
    assert command.aircraft_id == aircraft_id
    assert command.altitude == 12000.0


def test_altitude_controller_ignores_altitude_error_equal_to_tolerance() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=11900.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
        tolerance=100.0,
    )

    commands = controller.decide(observation)

    assert commands == []


def test_altitude_controller_creates_commands_for_all_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(
                location=Location(
                    altitude=10000.0,
                ),
            ),
            second_id: AircraftState(
                location=Location(
                    altitude=14000.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    commands = controller.decide(observation)

    assert len(commands) == 2

    first_command = commands[0]
    second_command = commands[1]

    assert first_command.aircraft_id == first_id
    assert first_command.altitude == 12000.0

    assert second_command.aircraft_id == second_id
    assert second_command.altitude == 12000.0


def test_altitude_controller_only_controls_assigned_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            first_id: AircraftState(
                location=Location(
                    altitude=10000.0,
                ),
            ),
            second_id: AircraftState(
                location=Location(
                    altitude=14000.0,
                ),
            ),
        },
    )

    controller = AltitudeController(
        target_altitude=12000.0,
        controlled_aircraft_ids={first_id},
    )

    commands = controller.decide(observation)

    assert len(commands) == 1

    command = commands[0]

    assert isinstance(command, AltitudeCommand)
    assert command.aircraft_id == first_id
    assert command.altitude == 12000.0


def test_altitude_controller_does_not_modify_observation() -> None:
    aircraft_id = uuid4()

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: AircraftState(
                location=Location(
                    altitude=10000.0,
                ),
            ),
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