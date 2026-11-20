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


def make_engine(aircraft_list, controllers, grant=True):
    world = World()
    for aircraft in aircraft_list:
        world.add_entity(aircraft)
    engine = SimulationEngine(world=world, controllers=controllers)
    if grant:
        for aircraft in aircraft_list:
            engine.command_processor.authority.grant(aircraft.id)
    return engine


def test_heading_controller_command_is_executed_by_simulation_engine() -> None:
    aircraft = Aircraft(state=AircraftState(heading=90.0, ground_speed=250.0))
    engine = make_engine([aircraft], [HeadingController(target_heading=270.0)])

    result = engine.tick()

    assert aircraft.state.target_heading == 270.0
    assert len(result.command_results) == 1
    assert result.command_results[0].success is True
    assert isinstance(result.command_results[0].command, HeadingCommand)

    # Standard rate (3 deg/s): a 180 deg turn takes 60 s.
    for _ in range(60):
        engine.tick()

    assert aircraft.state.heading == 270.0


def test_altitude_controller_climbs_at_performance_rate() -> None:
    aircraft = Aircraft(
        state=AircraftState(location=Location(altitude=10000.0)),
    )
    engine = make_engine([aircraft], [AltitudeController(target_altitude=12000.0)])

    result = engine.tick()

    assert len(result.command_results) == 1
    assert result.command_results[0].success is True
    assert aircraft.state.target_altitude == 12000.0
    # Default airliner climbs 2000 ft/min -> ~33 ft per second
    assert 10000.0 < aircraft.state.location.altitude < 10100.0

    for _ in range(60):
        engine.tick()

    assert aircraft.state.location.altitude == 12000.0
    assert aircraft.state.vertical_speed == 0.0


def test_speed_controller_command_is_executed_by_simulation_engine() -> None:
    aircraft = Aircraft(state=AircraftState(ground_speed=240.0))
    engine = make_engine([aircraft], [SpeedController(target_speed=250.0)])

    result = engine.tick()

    assert aircraft.state.target_speed == 250.0
    assert len(result.command_results) == 1
    assert result.command_results[0].success is True

    for _ in range(15):
        engine.tick()

    assert aircraft.state.ground_speed == 250.0


def test_vertical_speed_controller_command_is_executed_by_simulation_engine() -> None:
    aircraft = Aircraft()
    engine = make_engine(
        [aircraft],
        [VerticalSpeedController(target_vertical_speed=1000.0)],
    )

    result = engine.tick()

    assert aircraft.state.vertical_speed == 1000.0
    assert len(result.command_results) == 1
    assert result.command_results[0].success is True


def test_vertical_speed_units_are_feet_per_minute() -> None:
    aircraft = Aircraft(
        state=AircraftState(location=Location(altitude=10000.0)),
    )
    engine = make_engine(
        [aircraft],
        [VerticalSpeedController(target_vertical_speed=1000.0)],
    )

    for _ in range(61):
        engine.tick()

    # 60 s at +1000 ft/min (first tick applies the command)
    assert abs(aircraft.state.location.altitude - 11000.0) < 20.0


def test_multiple_controllers_are_executed_by_simulation_engine() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            heading=90.0,
            ground_speed=240.0,
            location=Location(altitude=10000.0),
        ),
    )
    engine = make_engine(
        [aircraft],
        [
            HeadingController(target_heading=270.0),
            SpeedController(target_speed=250.0),
            AltitudeController(target_altitude=12000.0),
        ],
    )

    result = engine.tick()

    assert len(result.command_results) == 3
    assert all(r.success for r in result.command_results)
    assert aircraft.state.target_heading == 270.0
    assert aircraft.state.target_speed == 250.0
    assert aircraft.state.target_altitude == 12000.0


def test_controller_does_not_repeat_clearance() -> None:
    aircraft = Aircraft(state=AircraftState(heading=90.0, ground_speed=250.0))
    engine = make_engine([aircraft], [HeadingController(target_heading=270.0)])

    first = engine.tick()
    second = engine.tick()
    third = engine.tick()

    assert len(first.command_results) == 1
    assert second.command_results == []
    assert third.command_results == []


def test_multiple_aircraft_are_controlled_by_simulation_engine() -> None:
    first = Aircraft(state=AircraftState(heading=90.0, ground_speed=240.0))
    second = Aircraft(state=AircraftState(heading=90.0, ground_speed=240.0))
    engine = make_engine(
        [first, second],
        [
            HeadingController(target_heading=270.0),
            SpeedController(target_speed=250.0),
        ],
    )

    result = engine.tick()

    assert len(result.command_results) == 4
    assert all(r.success for r in result.command_results)
    for aircraft in (first, second):
        assert aircraft.state.target_heading == 270.0
        assert aircraft.state.target_speed == 250.0


def test_controller_command_is_rejected_without_control_authority() -> None:
    aircraft = Aircraft(state=AircraftState(heading=90.0))
    engine = make_engine(
        [aircraft],
        [HeadingController(target_heading=270.0)],
        grant=False,
    )

    result = engine.tick()

    assert result.command_results[0].success is False
    assert "authority" in result.command_results[0].error
    assert aircraft.state.target_heading is None
    assert aircraft.state.heading == 90.0
