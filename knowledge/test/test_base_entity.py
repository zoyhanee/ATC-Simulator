from knowledge.base_entity import BaseEntity


def test_create_entity() -> None:
    entity = BaseEntity()

    assert entity.id is not None
    assert entity.name == ""


def test_entity_metadata() -> None:
    entity = BaseEntity()

    entity.metadata["airport"] = "RKSI"

    assert entity.metadata["airport"] == "RKSI"


def test_entities_have_unique_ids() -> None:
    entity1 = BaseEntity()
    entity2 = BaseEntity()

    assert entity1.id != entity2.id