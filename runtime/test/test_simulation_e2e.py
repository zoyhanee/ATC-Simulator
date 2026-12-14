from controller.rule_based_wao import RuleBasedWAO
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario


def test_transit_drill_runs_to_completion() -> None:
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="TRANSIT"))
    engine.set_controllers([RuleBasedWAO(engine.world.operations.airspace, "WAO1")])

    for _ in range(1800):
        if engine.is_finished():
            break
        engine.tick()

    result = engine.result()

    assert result.completed is True
    assert result.success is True
