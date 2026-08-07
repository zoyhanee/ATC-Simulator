from uuid import uuid4

from runtime.world import World


class DummyEntity:
    def __init__(self) -> None:
        self.id = uuid4()


def test_create_world() -> None:
    world = World()

    assert len(world) == 0
    assert world.environment is None
    assert world.state is None


def test_add_entity() -> None:
    world = World()

    entity = DummyEntity()

    world.add_entity(entity)

    assert len(world) == 1


def test_get_entity() -> None:
    world = World()

    entity = DummyEntity()

    world.add_entity(entity)

    assert world.get_entity(entity.id) is entity


def test_remove_entity() -> None:
    world = World()

    entity = DummyEntity()

    world.add_entity(entity)

    world.remove_entity(entity.id)

    assert len(world) == 0
    assert world.get_entity(entity.id) is None


def test_clear_world() -> None:
    world = World()

    world.add_entity(DummyEntity())
    world.add_entity(DummyEntity())

    assert len(world) == 2

    world.clear()

    assert len(world) == 0


def test_remove_unknown_entity() -> None:
    world = World()

    world.remove_entity(uuid4())

    assert len(world) == 0


def test_world_metadata() -> None:
    world = World()

    world.metadata["airport"] = "RKSI"

    assert world.metadata["airport"] == "RKSI"