from pytest import raises

from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.scenario_result import ScenarioResult


def test_base_scenario_is_abstract() -> None:
    with raises(TypeError):
        BaseScenario()


class DummyScenario(BaseScenario):
    def initialize(
        self,
        world: World,
    ) -> None:
        pass

    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        pass

    def completed(
        self,
        world: World,
    ) -> bool:
        return True
    
    def reset(
        self,
        world: World,
    ) -> None:
        pass


def test_create_scenario() -> None:
    scenario = DummyScenario()
    world = World()

    scenario.initialize(world)

    scenario.update(
        world,
        simulation_time=0.0,
    )

    assert scenario.completed(world) is True


def test_scenario_result_reports_completion() -> None:
    scenario = DummyScenario()
    world = World()

    scenario.initialize(world)

    result = scenario.result(world)

    assert isinstance(result, ScenarioResult)
    assert result.completed is True
    assert result.success is True
    assert result.reason is None
    
    
def test_scenario_result_uses_evaluation() -> None:
    scenario = DummyScenario()
    world = World()

    scenario.initialize(world)

    result = scenario.result(world)

    assert result.completed is True
    assert result.success is True