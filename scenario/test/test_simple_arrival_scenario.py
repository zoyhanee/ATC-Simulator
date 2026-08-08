from knowledge.aircraft import Aircraft
from runtime.world import World
from scenario.simple_arrival_scenario import SimpleArrivalScenario


def test_initialize_scenario() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    assert len(world) == 0
    assert len(scenario.spawn_manager.schedules) == 1
    
    schedule = scenario.spawn_manager.schedules[0]

    assert schedule.spawn_time == 0.0

    assert isinstance(
        schedule.aircraft,
        Aircraft,
    )


def test_scenario_not_completed_after_initialize() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    assert scenario.completed(world) is False

    
def test_initialize_creates_single_aircraft() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    schedule = scenario.spawn_manager.schedules[0]
    
    aircraft = schedule.aircraft

    assert aircraft.callsign == "KAL123"

    assert aircraft.flight_plan is not None

    assert aircraft.navigation is not None
        
    
def test_initialize_sets_route() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    aircraft = scenario.spawn_manager.schedules[0].aircraft

    navigation = aircraft.navigation

    assert navigation is not None
    
    assert len(navigation.route.legs) > 0
    

def test_update_spawns_ready_aircraft() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    assert len(world) == 0

    scenario.update(
        world,
        simulation_time=0.0,
    )

    assert len(world) == 1

    aircraft = next(world.aircraft())

    assert aircraft.callsign == "KAL123"
    

def test_update_spawns_aircraft_only_once() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    scenario.update(
        world,
        simulation_time=0.0,
    )

    scenario.update(
        world,
        simulation_time=100.0,
    )

    assert len(world) == 1
    
    aircraft = next(world.aircraft())
    
    assert aircraft.callsign == "KAL123"

    assert scenario.spawn_manager.completed()
    

def test_update_does_not_spawn_before_time() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    scenario.update(
        world,
        simulation_time=-1.0,
    )

    assert len(world) == 0

    assert len(scenario.spawn_manager.schedules) == 1
    

def test_completed_after_all_spawns() -> None:
    scenario = SimpleArrivalScenario()

    world = World()

    scenario.initialize(world)

    assert not scenario.completed(world)

    scenario.update(
        world,
        simulation_time=0.0,
    )
    
    assert len(world) == 1

    assert scenario.completed(world)