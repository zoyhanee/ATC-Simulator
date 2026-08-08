from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from knowledge.aircraft import Aircraft
from knowledge.base_entity import BaseEntity


@dataclass(slots=True)
class World:
    """
    Represents the complete simulation world.

    The world owns every simulation entity and provides
    domain-oriented access to them.
    """

    entities: dict[UUID, BaseEntity] = field(default_factory=dict)

    environment: Any | None = None

    state: Any | None = None

    metadata: dict[str, Any] = field(default_factory=dict)

    def add_entity(
        self,
        entity: BaseEntity,
    ) -> None:
        """
        Add an entity to the world.
        """

        self.entities[entity.id] = entity

    def remove_entity(
        self,
        entity_id: UUID,
    ) -> None:
        """
        Remove an entity from the world.
        """

        self.entities.pop(entity_id, None)

    def get_entity(
        self,
        entity_id: UUID,
    ) -> BaseEntity | None:
        """
        Return an entity by its identifier.
        """

        return self.entities.get(entity_id)

    def has_entity(
        self,
        entity_id: UUID,
    ) -> bool:
        """
        Return True if the entity exists.
        """

        return entity_id in self.entities

    def aircraft(self) -> Iterator[Aircraft]:
        """
        Iterate over all aircraft in the world.
        """

        for entity in self:
            if isinstance(entity, Aircraft):
                yield entity

    def clear(self) -> None:
        """
        Remove all entities from the world.
        """

        self.entities.clear()

    def __contains__(
        self,
        entity_id: UUID,
    ) -> bool:
        return entity_id in self.entities

    def __iter__(self) -> Iterator[BaseEntity]:
        """
        Iterate over all entities in the world.
        """

        return iter(self.entities.values())

    def __len__(self) -> int:
        """
        Return the number of entities in the world.
        """

        return len(self.entities)