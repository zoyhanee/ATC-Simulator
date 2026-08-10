import pytest
from runtime.event import BaseEvent

from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint
from knowledge.flight_rules import FlightRules

from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from commands.heading_command import HeadingCommand
from scenario.simple_arrival_scenario import SimpleArrivalScenario
from controller.heading_controller import HeadingController


class DummyEvent(BaseEvent):
    pass


def create_engine() -> SimulationEngine:
    return SimulationEngine(
        World(),
    )


def create_engine_with_aircraft() -> tuple[
    SimulationEngine,
    Aircraft,
]:
    world = World()
    aircraft = Aircraft()

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    return engine, aircraft


def test_create_engine() -> None:
    engine = create_engine()

    assert engine.clock.tick == 0


def test_tick_advances_clock() -> None:
    engine = create_engine()

    engine.tick()

    assert engine.clock.tick == 1


def test_ready_events_are_returned() -> None:
    engine = create_engine()

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    result = engine.tick()

    assert len(result.events) == 1
    assert result.events[0] is event


def test_engine_processes_events() -> None:
    engine = create_engine()

    received_world: World | None = None
    received_event: BaseEvent | None = None

    def handler(
        world: World,
        event: BaseEvent,
    ) -> None:
        nonlocal received_world, received_event

        received_world = world
        received_event = event

    engine.event_processor.register(
        DummyEvent,
        handler,
    )

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    result = engine.tick()

    assert len(result.events) == 1
    assert result.events[0] is event

    assert received_world is engine.world
    assert received_event is event


def test_reset_engine() -> None:
    engine = create_engine()

    engine.scheduler.schedule(
        DummyEvent(tick=1),
    )

    engine.tick()
    engine.reset()

    assert engine.clock.tick == 0
    assert engine.scheduler.empty()


def test_engine_updates_aircraft_dynamics() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90
    aircraft.state.ground_speed = 250

    previous_location = aircraft.state.location

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.tick()

    assert aircraft.state.location != previous_location


def test_engine_updates_navigation_and_physics() -> None:
    waypoint = Waypoint(
        identifier="DOGOS",
        location=Location(
            latitude=38.0,
            longitude=126.0,
        ),
    )

    route = Route(
        legs=[
            RouteLeg(
                start=None,
                end=waypoint,
            ),
        ],
    )

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
            ground_speed=250,
        ),
    )

    aircraft.navigation = RouteNavigation(route)

    world = World()
    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    initial_location = aircraft.state.location

    engine.tick()

    assert aircraft.state.heading == 0.0
    assert aircraft.state.location != initial_location


def test_engine_initializes_scenario() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    assert engine.scenario is scenario
    assert len(world) == 0
    assert len(scenario.spawn_manager.schedules) == 1


def test_engine_updates_scenario() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    assert len(world) == 0

    engine.tick()

    assert len(world) == 1

    aircraft = next(world.aircraft())

    assert aircraft.callsign == "KAL123"


def test_engine_creates_command_processor() -> None:
    engine = create_engine()

    assert engine.command_processor.world is engine.world


def test_engine_creates_control_authority() -> None:
    engine = create_engine()

    assert engine.command_processor.authority is not None


def test_engine_processes_heading_command() -> None:
    engine, aircraft = create_engine_with_aircraft()

    engine.command_processor.process(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    assert aircraft.state.heading == 270.0


def test_engine_creates_command_queue() -> None:
    engine = create_engine()

    assert engine.command_queue.empty()


def test_engine_processes_queued_command() -> None:
    engine, aircraft = create_engine_with_aircraft()

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    assert aircraft.state.heading == 0.0

    engine.tick()

    assert aircraft.state.heading == 270.0


def test_engine_processes_multiple_commands_in_order() -> None:
    engine, aircraft = create_engine_with_aircraft()

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=90.0,
        )
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=180.0,
        )
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    assert aircraft.state.heading == 0.0

    engine.tick()

    assert aircraft.state.heading == 270.0
    assert engine.command_queue.empty()


def test_engine_stops_command_processing_on_failure() -> None:
    engine, aircraft = create_engine_with_aircraft()

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=90.0,
        )
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=360.0,
        )
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    with pytest.raises(ValueError):
        engine.tick()

    assert aircraft.state.heading == 90.0
    assert not engine.command_queue.empty()


def test_engine_stores_command_results() -> None:
    engine, aircraft = create_engine_with_aircraft()

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    engine.command_queue.push(command)

    engine.tick()

    assert len(engine.last_command_results) == 1

    result = engine.last_command_results[0]

    assert result.success is True
    assert result.command is command
    assert result.error is None


def test_engine_stores_multiple_command_results() -> None:
    engine, aircraft = create_engine_with_aircraft()

    first = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=90.0,
    )

    second = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=180.0,
    )

    engine.command_queue.push(first)
    engine.command_queue.push(second)

    engine.tick()

    assert len(engine.last_command_results) == 2

    assert engine.last_command_results[0].command is first
    assert engine.last_command_results[1].command is second
    

def test_engine_tick_returns_step_result() -> None:
    engine = create_engine()

    result = engine.tick()

    assert result.tick == 1
    assert result.events == []
    assert result.command_results == []
    

def test_engine_tick_result_contains_processed_events() -> None:
    engine = create_engine()

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    result = engine.tick()

    assert result.tick == 1
    assert len(result.events) == 1
    assert result.events[0] is event
    

def test_engine_tick_result_contains_command_results() -> None:
    engine, aircraft = create_engine_with_aircraft()

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    engine.command_queue.push(command)

    result = engine.tick()

    assert result.tick == 1

    assert len(result.command_results) == 1

    command_result = result.command_results[0]

    assert command_result.success is True
    assert command_result.command is command
    

def test_reset_clears_command_queue() -> None:
    world = World()
    engine = SimulationEngine(world)

    aircraft = Aircraft()
    world.add_entity(aircraft)

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    assert not engine.command_queue.empty()

    engine.reset()

    assert engine.command_queue.empty()
    

def test_reset_clears_last_command_results() -> None:
    world = World()

    aircraft = Aircraft()
    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    engine.command_queue.push(
        HeadingCommand(
            aircraft_id=aircraft.id,
            heading=270.0,
        )
    )

    engine.tick()

    assert len(engine.last_command_results) == 1

    engine.reset()

    assert engine.last_command_results == []
    

def test_reset_clears_runtime_state() -> None:
    world = World()
    engine = SimulationEngine(world)

    engine.scheduler.schedule(
        DummyEvent(tick=10),
        execute_tick=10,
    )

    engine.tick()

    assert engine.clock.tick == 1
    assert not engine.scheduler.empty()

    engine.reset()

    assert engine.clock.tick == 0
    assert engine.scheduler.empty()
    

def test_engine_discards_failed_command() -> None:
    world = World()

    aircraft = Aircraft()
    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    valid = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=90.0,
    )

    invalid = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=360.0,
    )

    remaining = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    engine.command_queue.push(valid)
    engine.command_queue.push(invalid)
    engine.command_queue.push(remaining)

    with pytest.raises(ValueError):
        engine.tick()

    assert aircraft.state.heading == 90.0

    assert not engine.command_queue.empty()

    queued_command = engine.command_queue.pop()

    assert queued_command is remaining
    

def test_engine_processes_remaining_command_on_next_tick() -> None:
    world = World()

    aircraft = Aircraft()
    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.command_processor.authority.grant(
        aircraft.id,
    )

    invalid = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=360.0,
    )

    remaining = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=270.0,
    )

    engine.command_queue.push(invalid)
    engine.command_queue.push(remaining)

    with pytest.raises(ValueError):
        engine.tick()

    assert aircraft.state.heading == 0.0

    engine.tick()

    assert aircraft.state.heading == 270.0
    assert engine.command_queue.empty()
    

def test_engine_stores_failed_command_result() -> None:
    engine, aircraft = create_engine_with_aircraft()

    command = HeadingCommand(
        aircraft_id=aircraft.id,
        heading=360.0,
    )

    engine.command_queue.push(command)

    with pytest.raises(ValueError):
        engine.tick()

    assert len(engine.last_command_results) == 1

    result = engine.last_command_results[0]

    assert result.success is False
    assert result.command is command
    assert result.error == "Heading must be in the range [0, 360)."
    

def test_engine_tick_result_contains_observation() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90.0
    aircraft.state.ground_speed = 250.0

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.observation.tick == result.tick

    state = result.observation.aircraft_states[aircraft.id]

    assert state.heading == aircraft.state.heading
    assert state.ground_speed == aircraft.state.ground_speed
    

def test_engine_runs_controller_and_processes_commands() -> None:
    world = World()

    aircraft = Aircraft()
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
    assert result.command_results[0].success is True
    

def test_engine_detects_conflict() -> None:
    world = World()

    first = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.0,
                altitude=10000.0,
            ),
            heading=90.0,
        ),
    )

    second = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.01,
                altitude=10500.0,
            ),
            heading=270.0,
        ),
    )

    world.add_entity(first)
    world.add_entity(second)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert len(result.conflicts) == 1

    conflict = result.conflicts[0]

    assert conflict.first_aircraft_id == first.id
    assert conflict.second_aircraft_id == second.id
    assert conflict.separation.is_separated is False
    

def test_engine_returns_no_conflicts_when_aircraft_are_separated() -> None:
    world = World()

    first = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.0,
                altitude=10000.0,
            ),
            heading=90.0,
        ),
    )

    second = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.1,
                altitude=12000.0,
            ),
            heading=270.0,
        ),
    )

    world.add_entity(first)
    world.add_entity(second)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.conflicts == []
    
    
def test_simulation_engine_returns_incomplete_scenario_result() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    result = engine.tick()

    assert result.scenario_result is not None
    assert result.scenario_result.completed is False
    assert result.scenario_result.success is False
    

def test_simulation_engine_returns_completed_scenario_result() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    engine.tick()

    aircraft = next(world.aircraft())

    assert aircraft.navigation is not None

    aircraft.navigation.current_leg_index = (
        len(aircraft.navigation.route)
    )

    result = engine.tick()

    assert result.scenario_result is not None
    assert result.scenario_result.completed is True
    assert result.scenario_result.success is True
      

def test_tick_has_no_scenario_result_without_scenario() -> None:
    world = World()

    engine = SimulationEngine(
        world=world,
    )

    result = engine.tick()

    assert result.scenario_result is None
    

def test_simulation_engine_returns_score_result() -> None:
    world = World()

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.score_result is not None
    assert result.score_result.previous_score == 1000.0
    assert result.score_result.current_score == 1000.0
    assert result.score_result.score_delta == 0.0
    assert result.score_result.conflict_count == 0
    assert result.score_result.conflict_penalty == 0.0
    

def test_simulation_engine_score_result_reflects_conflicts() -> None:
    world = World()

    first = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.0,
                altitude=10000.0,
            ),
            heading=90.0,
        ),
    )

    second = Aircraft(
        flight_rules=FlightRules.IFR,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=0.01,
                altitude=10500.0,
            ),
            heading=270.0,
        ),
    )

    world.add_entity(first)
    world.add_entity(second)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.score_result is not None
    assert result.score_result.conflict_count == 1
    assert result.score_result.previous_score == 1000.0
    assert result.score_result.score_delta == -10.0
    assert result.score_result.current_score == 990.0
    assert result.score_result.conflict_penalty == 10.0
    

def test_simulation_engine_result_is_incomplete_without_scenario() -> None:
    world = World()

    engine = SimulationEngine(world)

    result = engine.result()

    assert result.completed is False
    assert result.success is False
    assert result.final_score == 1000.0
    assert result.scenario_result is None
    

def test_simulation_engine_result_contains_scenario_result() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    result = engine.result()

    assert result.completed is False
    assert result.success is False
    assert result.final_score == 1000.0
    assert result.scenario_result is not None
    

def test_simulation_engine_is_not_finished_without_completed_scenario() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    assert engine.is_finished() is False
    

def test_simulation_engine_is_finished_after_scenario_completion() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    engine.tick()

    aircraft = next(world.aircraft())

    assert aircraft.navigation is not None

    aircraft.navigation.current_leg_index = (
        len(aircraft.navigation.route)
    )

    assert engine.is_finished() is True
    

def test_simulation_engine_without_scenario_is_not_finished() -> None:
    world = World()

    engine = SimulationEngine(world)

    assert engine.is_finished() is False
    
def test_simulation_engine_reset_resets_scenario_state() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    engine.tick()

    aircraft = next(world.aircraft())

    assert aircraft.navigation is not None

    aircraft.navigation.current_leg_index = (
        len(aircraft.navigation.route)
    )

    assert engine.is_finished() is True

    engine.reset()

    assert engine.clock.tick == 0
    assert engine.is_finished() is False
    assert len(world) == 0
    assert scenario.spawn_manager.completed() is False
    assert scenario.spawned_aircraft_ids == set()  

def test_simulation_engine_can_restart_scenario_after_reset() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    engine.tick()

    aircraft = next(world.aircraft())

    assert aircraft.navigation is not None

    aircraft.navigation.current_leg_index = (
        len(aircraft.navigation.route)
    )

    assert engine.is_finished() is True

    engine.reset()

    assert engine.clock.tick == 0
    assert engine.is_finished() is False
    assert len(world) == 0

    engine.tick()

    assert len(world) == 1

    new_aircraft = next(world.aircraft())

    assert new_aircraft.callsign == "KAL123"
    

def test_simulation_engine_is_finished_matches_result() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    engine.tick()

    assert engine.is_finished() is False
    assert engine.is_finished() == engine.result().completed