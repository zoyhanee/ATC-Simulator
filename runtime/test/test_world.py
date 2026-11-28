from uuid import uuid4

from knowledge.base_entity import BaseEntity
from runtime.world import World


def test_create_world() -> None:
    world = World()

    assert len(world) == 0
    assert world.environment is None
    assert world.state.entity_states == {} and world.state.tick == 0


def test_add_entity() -> None:
    world = World()

    entity = BaseEntity(name="Aircraft")

    world.add_entity(entity)

    assert len(world) == 1
    assert world.has_entity(entity.id)


def test_get_entity() -> None:
    world = World()

    entity = BaseEntity(name="Aircraft")

    world.add_entity(entity)

    assert world.get_entity(entity.id) is entity


def test_remove_entity() -> None:
    world = World()

    entity = BaseEntity(name="Aircraft")

    world.add_entity(entity)

    world.remove_entity(entity.id)

    assert len(world) == 0
    assert world.get_entity(entity.id) is None
    assert not world.has_entity(entity.id)


def test_clear_world() -> None:
    world = World()

    world.add_entity(BaseEntity(name="A"))
    world.add_entity(BaseEntity(name="B"))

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


def test_iterate_entities() -> None:
    world = World()

    entity1 = BaseEntity(name="A")
    entity2 = BaseEntity(name="B")

    world.add_entity(entity1)
    world.add_entity(entity2)

    entities = list(world)

    assert len(entities) == 2
    assert entity1 in entities
    assert entity2 in entities