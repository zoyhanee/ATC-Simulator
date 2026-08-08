from pytest import raises

from runtime.world import World
from scenario.base_scenario import BaseScenario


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


def test_create_scenario() -> None:
    scenario = DummyScenario()

    world = World()

    scenario.initialize(world)

    scenario.update(
        world,
        simulation_time=0.0,
    )

    assert scenario.completed(world) is True