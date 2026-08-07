from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass(slots=True)
class World:
    """
    Central container for the simulation world.

    The World owns all simulation entities and global state.
    """

    entities: dict[UUID, Any] = field(default_factory=dict)

    environment: Any | None = None

    state: Any | None = None

    metadata: dict[str, Any] = field(default_factory=dict)

    def add_entity(self, entity: Any) -> None:
        """
        Register an entity in the world.
        """
        self.entities[entity.id] = entity

    def remove_entity(self, entity_id: UUID) -> None:
        """
        Remove an entity from the world.
        """
        self.entities.pop(entity_id, None)

    def get_entity(self, entity_id: UUID) -> Any | None:
        """
        Retrieve an entity by its ID.
        """
        return self.entities.get(entity_id)

    def clear(self) -> None:
        """
        Remove all entities from the world.
        """
        self.entities.clear()

    def __len__(self) -> int:
        return len(self.entities)