import pytest
from commands.heading_command import HeadingCommand
from controller.altitude_controller import AltitudeController
from controller.heading_controller import HeadingController
from controller.speed_controller import SpeedController
from controller.vertical_speed_controller import VerticalSpeedController
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


def test_heading_controller_command_is_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
        ),
    )

    world.add_entity(aircraft)

    controller = HeadingController(
        target_heading=270.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert aircraft.state.heading == 270.0

    assert len(result.command_results) == 1

    command_result = result.command_results[0]

    assert command_result.success is True
    assert isinstance(
        command_result.command,
        HeadingCommand,
    )


def test_altitude_controller_command_is_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                altitude=10000.0,
            ),
        ),
    )

    world.add_entity(aircraft)

    controller = AltitudeController(
        target_altitude=12000.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert len(result.command_results) == 1
    assert result.command_results[0].success is True

    assert aircraft.state.location.altitude >= 12000.0


def test_speed_controller_command_is_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            ground_speed=200.0,
        ),
    )

    world.add_entity(aircraft)

    controller = SpeedController(
        target_speed=250.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert aircraft.state.ground_speed == 250.0

    assert len(result.command_results) == 1
    assert result.command_results[0].success is True


def test_vertical_speed_controller_command_is_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            vertical_speed=500.0,
        ),
    )

    world.add_entity(aircraft)

    controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert aircraft.state.vertical_speed == 1000.0

    assert len(result.command_results) == 1
    assert result.command_results[0].success is True


def test_multiple_controllers_are_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
            ground_speed=200.0,
            vertical_speed=500.0,
            location=Location(
                altitude=10000.0,
            ),
        ),
    )

    world.add_entity(aircraft)

    heading_controller = HeadingController(
        target_heading=270.0,
    )

    altitude_controller = AltitudeController(
        target_altitude=12000.0,
    )

    speed_controller = SpeedController(
        target_speed=250.0,
    )

    vertical_speed_controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[
            heading_controller,
            altitude_controller,
            speed_controller,
            vertical_speed_controller,
        ],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert len(result.command_results) == 4

    assert all(
        command_result.success
        for command_result in result.command_results
    )

    assert aircraft.state.heading == 270.0
    assert aircraft.state.ground_speed == 250.0
    assert aircraft.state.vertical_speed == 1000.0

    assert aircraft.state.location.altitude >= 12000.0
    

def test_controller_does_not_repeat_command_after_reaching_target() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
        ),
    )

    world.add_entity(aircraft)

    controller = HeadingController(
        target_heading=270.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    first_result = engine.tick()

    assert aircraft.state.heading == 270.0
    assert len(first_result.command_results) == 1
    assert first_result.command_results[0].success is True

    second_result = engine.tick()

    assert aircraft.state.heading == 270.0
    assert second_result.command_results == []

    third_result = engine.tick()

    assert aircraft.state.heading == 270.0
    assert third_result.command_results == []
    

def test_multiple_controllers_stop_commanding_after_reaching_targets() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
            ground_speed=200.0,
            vertical_speed=500.0,
            location=Location(
                altitude=10000.0,
            ),
        ),
    )

    world.add_entity(aircraft)

    controllers = [
        HeadingController(
            target_heading=270.0,
        ),
        SpeedController(
            target_speed=250.0,
        ),
        VerticalSpeedController(
            target_vertical_speed=1000.0,
        ),
    ]

    engine = SimulationEngine(
        world=world,
        controllers=controllers,
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    first_result = engine.tick()

    assert len(first_result.command_results) == 3

    assert aircraft.state.heading == 270.0
    assert aircraft.state.ground_speed == 250.0
    assert aircraft.state.vertical_speed == 1000.0

    second_result = engine.tick()

    assert second_result.command_results == []
    

def test_altitude_and_vertical_speed_controllers_run_together() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            vertical_speed=500.0,
            location=Location(
                altitude=10000.0,
            ),
        ),
    )

    world.add_entity(aircraft)

    altitude_controller = AltitudeController(
        target_altitude=12000.0,
    )

    vertical_speed_controller = VerticalSpeedController(
        target_vertical_speed=1000.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[
            altitude_controller,
            vertical_speed_controller,
        ],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    result = engine.tick()

    assert len(result.command_results) == 2

    assert all(
        command_result.success
        for command_result in result.command_results
    )

    assert aircraft.state.vertical_speed == 1000.0
    assert aircraft.state.location.altitude >= 12000.0
    

def test_multiple_aircraft_are_controlled_by_simulation_engine() -> None:
    world = World()

    first_aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
            ground_speed=200.0,
        ),
    )

    second_aircraft = Aircraft(
        state=AircraftState(
            heading=180.0,
            ground_speed=300.0,
        ),
    )

    world.add_entity(first_aircraft)
    world.add_entity(second_aircraft)

    heading_controller = HeadingController(
        target_heading=270.0,
    )

    speed_controller = SpeedController(
        target_speed=250.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[
            heading_controller,
            speed_controller,
        ],
    )

    engine.command_processor.authority.grant(
        first_aircraft.id,
    )
    engine.command_processor.authority.grant(
        second_aircraft.id,
    )

    result = engine.tick()

    assert len(result.command_results) == 4

    assert first_aircraft.state.heading == 270.0
    assert first_aircraft.state.ground_speed == 250.0

    assert second_aircraft.state.heading == 270.0
    assert second_aircraft.state.ground_speed == 250.0

    assert all(
        command_result.success
        for command_result in result.command_results
    )

    
def test_controller_command_is_rejected_without_control_authority() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
        ),
    )

    world.add_entity(aircraft)

    controller = HeadingController(
        target_heading=270.0,
    )

    engine = SimulationEngine(
        world=world,
        controllers=[controller],
    )

    with pytest.raises(
        PermissionError,
        match="Controller does not have authority over the target aircraft.",
    ):
        engine.tick()

    assert aircraft.state.heading == 90.0