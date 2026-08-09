import pytest
from uuid import uuid4

from controller.base_controller import BaseController
from controller.heading_controller import HeadingController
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
    

def test_controller_controls_all_aircraft_by_default() -> None:
    controller = HeadingController(
        target_heading=270.0,
    )

    first_id = uuid4()
    second_id = uuid4()

    assert controller.controls_aircraft(first_id)
    assert controller.controls_aircraft(second_id)
    
def test_controller_controls_only_assigned_aircraft() -> None:
    first_id = uuid4()
    second_id = uuid4()

    controller = HeadingController(
        target_heading=270.0,
        controlled_aircraft_ids={first_id},
    )

    assert controller.controls_aircraft(first_id)
    assert not controller.controls_aircraft(second_id)