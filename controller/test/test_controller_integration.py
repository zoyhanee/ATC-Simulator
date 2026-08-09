from commands.heading_command import HeadingCommand
from controller.heading_controller import HeadingController
from controller.altitude_controller import AltitudeController
from controller.speed_controller import SpeedController
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


def test_controller_command_is_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft()
    aircraft.state.heading = 90.0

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

    assert aircraft.state.location.altitude == 12000.0

    assert len(result.command_results) == 1
    assert result.command_results[0].success is True
    

def test_multiple_controllers_are_executed_by_simulation_engine() -> None:
    world = World()

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                altitude=10000.0,
            ),
            heading=90.0,
            ground_speed=200.0,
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

    engine = SimulationEngine(
        world=world,
        controllers=[
            heading_controller,
            altitude_controller,
            speed_controller,
        ],
    )

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    engine.tick()

    assert aircraft.state.heading == 270.0
    assert aircraft.state.location.altitude == 12000.0
    assert aircraft.state.ground_speed == 250.0