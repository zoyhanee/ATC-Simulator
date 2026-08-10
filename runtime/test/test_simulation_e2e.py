from navigation.navigation_math import NavigationMath
from scenario.simple_arrival_scenario import SimpleArrivalScenario
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


def test_simple_arrival_scenario_runs_to_completion() -> None:
    world = World()
    scenario = SimpleArrivalScenario()

    engine = SimulationEngine(
        world=world,
        scenario=scenario,
    )

    max_ticks = 1700

    for _ in range(max_ticks):
        if engine.is_finished():
            break

        engine.tick()

    result = engine.result()

    assert result.completed is True
    assert result.success is True