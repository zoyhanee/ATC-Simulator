from conflict.conflict_detector import ConflictDetector
from runtime.world import World
from runtime.simulation_engine import SimulationEngine
from scenario.conflict_scenario import ConflictScenario


def test_conflict_scenario_creates_two_aircraft() -> None:
    world = World()
    scenario = ConflictScenario()

    scenario.initialize(world)

    aircraft = list(world.aircraft())

    assert len(aircraft) == 2

    callsigns = {
        aircraft[0].callsign,
        aircraft[1].callsign,
    }

    assert callsigns == {
        "KAL123",
        "AAR456",
    }

def test_conflict_scenario_aircraft_are_on_collision_course() -> None:
    world = World()
    scenario = ConflictScenario()

    scenario.initialize(world)

    aircraft = list(world.aircraft())

    assert len(aircraft) == 2

    first = aircraft[0]
    second = aircraft[1]

    assert (
        first.state.location.altitude
        == second.state.location.altitude
    )

    assert first.state.heading == 90.0
    assert second.state.heading == 270.0

def test_conflict_scenario_eventually_produces_conflict() -> None:
    world = World()
    scenario = ConflictScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    conflict_found = False

    for _ in range(1000):
        result = engine.tick()

        if result.conflicts:
            conflict_found = True
            break

    assert conflict_found is True