from runtime.event import BaseEvent
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint

from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.simple_arrival_scenario import SimpleArrivalScenario



class DummyEvent(BaseEvent):
    pass


def test_create_engine() -> None:
    world = World()

    engine = SimulationEngine(world)

    assert engine.world is world
    assert engine.clock.tick == 0


def test_tick_advances_clock() -> None:
    world = World()

    engine = SimulationEngine(world)

    engine.tick()

    assert engine.clock.tick == 1


def test_ready_events_are_returned() -> None:
    world = World()

    engine = SimulationEngine(world)

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    processed_events = engine.tick()

    assert len(processed_events) == 1
    assert processed_events[0] is event


def test_engine_processes_events() -> None:
    world = World()

    engine = SimulationEngine(world)

    received_world: World | None = None
    received_event: BaseEvent | None = None

    def handler(w: World, event: BaseEvent) -> None:
        nonlocal received_world, received_event

        received_world = w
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

    processed_events = engine.tick()

    assert len(processed_events) == 1
    assert processed_events[0] is event

    assert received_world is world
    assert received_event is event


def test_reset_engine() -> None:
    world = World()

    engine = SimulationEngine(world)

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

    previous = aircraft.state.location

    world.add_entity(aircraft)

    engine = SimulationEngine(world)

    engine.tick()

    assert aircraft.state.location != previous
    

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

    initial_heading = aircraft.state.heading
    initial_location = aircraft.state.location

    engine.tick()

    assert aircraft.state.heading == 0.0
    assert aircraft.state.location != initial_location
    

def test_engine_accepts_scenario() -> None:
    world = World()

    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    assert engine.scenario is scenario
    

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