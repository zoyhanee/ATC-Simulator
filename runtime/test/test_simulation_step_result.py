from commands.command_result import CommandResult
from runtime.event import BaseEvent
from runtime.world import World
from knowledge.location import Location
from runtime.simulation_engine import SimulationEngine
from runtime.simulation_step_result import SimulationStepResult
from knowledge.aircraft import Aircraft



class DummyEvent(BaseEvent):
    pass


def test_create_step_result() -> None:
    result = SimulationStepResult(
        tick=1,
    )

    assert result.tick == 1
    assert result.events == []
    assert result.command_results == []


def test_step_result_stores_events() -> None:
    event = DummyEvent(tick=1)

    result = SimulationStepResult(
        tick=1,
        events=[event],
    )

    assert len(result.events) == 1
    assert result.events[0] is event


def test_step_result_stores_command_results() -> None:
    command_result = CommandResult(
        success=True,
        command=None,
        error=None,
    )

    result = SimulationStepResult(
        tick=1,
        command_results=[command_result],
    )

    assert len(result.command_results) == 1
    assert result.command_results[0] is command_result


def test_step_result_is_immutable() -> None:
    result = SimulationStepResult(
        tick=1,
    )

    try:
        result.tick = 2
    except AttributeError:
        pass
    else:
        raise AssertionError(
            "SimulationStepResult should be immutable."
        )
        
    
def test_step_result_contains_aircraft_state_snapshot() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90.0
    aircraft.state.ground_speed = 250.0

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert aircraft.id in result.aircraft_states

    state = result.aircraft_states[aircraft.id]

    assert state.heading == aircraft.state.heading
    assert state.ground_speed == aircraft.state.ground_speed
    

def test_step_result_aircraft_state_is_snapshot() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90.0

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    snapshot = result.aircraft_states[aircraft.id]

    aircraft.state.heading = 180.0

    assert snapshot.heading == 90.0
    

def test_step_result_contains_all_aircraft_state_snapshots() -> None:
    world = World()

    first = Aircraft()
    second = Aircraft()

    first.state.heading = 90.0
    first.state.ground_speed = 250.0

    second.state.heading = 180.0
    second.state.ground_speed = 300.0

    world.add_entity(first)
    world.add_entity(second)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert set(result.aircraft_states) == {
        first.id,
        second.id,
    }

    first_snapshot = result.aircraft_states[first.id]
    second_snapshot = result.aircraft_states[second.id]

    assert first_snapshot.heading == first.state.heading
    assert first_snapshot.ground_speed == first.state.ground_speed

    assert second_snapshot.heading == second.state.heading
    assert second_snapshot.ground_speed == second.state.ground_speed
    

def test_step_result_aircraft_state_snapshots_are_independent() -> None:
    world = World()

    first = Aircraft()
    second = Aircraft()

    first.state.heading = 90.0
    second.state.heading = 180.0

    world.add_entity(first)
    world.add_entity(second)

    engine = SimulationEngine(world)

    result = engine.tick()

    first_snapshot = result.aircraft_states[first.id]
    second_snapshot = result.aircraft_states[second.id]

    first.state.heading = 270.0
    second.state.heading = 45.0

    assert first_snapshot.heading == 90.0
    assert second_snapshot.heading == 180.0
    

def test_step_result_aircraft_location_is_snapshot() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.location = Location(
        latitude=37.5,
        longitude=126.5,
        altitude=10000.0,
    )

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    snapshot = result.aircraft_states[aircraft.id]

    assert snapshot.location == aircraft.state.location
    assert snapshot is not aircraft.state   # Location is immutable and may be shared
    

def test_step_result_preserves_previous_location_after_aircraft_moves() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.location = Location(
        latitude=37.5,
        longitude=126.5,
        altitude=10000.0,
    )

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    snapshot = result.aircraft_states[aircraft.id]

    aircraft.state.location = Location(
        latitude=38.0,
        longitude=127.0,
        altitude=12000.0,
    )

    assert snapshot.location.latitude == 37.5
    assert snapshot.location.longitude == 126.5
    assert snapshot.location.altitude == 10000.0
    

def test_step_result_contains_observation() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90.0
    aircraft.state.ground_speed = 250.0

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.observation is not None
    assert result.observation.tick == result.tick
    assert aircraft.id in result.observation.aircraft_states

    observation_state = (
        result.observation.aircraft_states[aircraft.id]
    )

    assert observation_state.heading == 90.0
    assert observation_state.ground_speed == 250.0
    

def test_step_result_observation_is_snapshot() -> None:
    world = World()

    aircraft = Aircraft()

    aircraft.state.heading = 90.0

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    result = engine.tick()

    assert result.observation is not None

    snapshot = result.observation.aircraft_states[
        aircraft.id
    ]

    aircraft.state.heading = 180.0

    assert snapshot.heading == 90.0