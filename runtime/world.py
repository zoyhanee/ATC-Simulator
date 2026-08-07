from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID
from knowledge.base_entity import BaseEntity


@dataclass(slots=True)
class World:
    entities: dict[UUID, BaseEntity] = field(default_factory=dict)

    environment: Any | None = None

    state: Any | None = None

    metadata: dict[str, Any] = field(default_factory=dict)

    def add_entity(self, entity: BaseEntity) -> None:
        self.entities[entity.id] = entity

    def remove_entity(self, entity_id: UUID) -> None:
        self.entities.pop(entity_id, None)

    def get_entity(self, entity_id: UUID) -> BaseEntity | None:
        return self.entities.get(entity_id)

    def has_entity(self, entity_id: UUID) -> bool:
        return entity_id in self.entities

    def clear(self) -> None:
        self.entities.clear()

    def __contains__(self, entity_id: UUID) -> bool:
        return entity_id in self.entities

    def __iter__(self):
        return iter(self.entities.values())

    def __len__(self) -> int:
        return len(self.entities)