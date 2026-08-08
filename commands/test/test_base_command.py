from uuid import uuid4

from pytest import raises

from commands.base_command import BaseCommand
from runtime.world import World


def test_base_command_is_abstract() -> None:
    with raises(TypeError):
        BaseCommand()


class DummyCommand(BaseCommand):
    def __init__(self) -> None:
        self.aircraft_id = uuid4()

    def validate(
        self,
        world: World,
    ) -> None:
        pass

    def execute(
        self,
        world: World,
    ) -> None:
        pass


def test_implement_base_command() -> None:
    command = DummyCommand()

    world = World()

    command.validate(world)
    command.execute(world)

    assert command.aircraft_id is not None