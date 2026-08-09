import pytest

from controller.base_controller import BaseController
from runtime.observation import Observation


class DummyController(BaseController):
    def decide(self, observation: Observation) -> list:
        return []


def test_controller_can_be_created() -> None:
    controller = DummyController()

    assert controller is not None


def test_controller_decides_commands() -> None:
    controller = DummyController()

    observation = Observation(
        tick=1,
    )

    commands = controller.decide(observation)

    assert commands == []