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

    # Operational context (operations.operations.Operations) used by
    # mission scenarios: airspace, sorties, MOA board, handoffs.
    operations: Any | None = None

    # Domain events emitted during the current tick. Drained by the
    # SimulationEngine into the SimulationStepResult.
    pending_events: list[Any] = field(default_factory=list)

    def emit(self, event: Any) -> None:
        """
        Emit a domain event for the current tick.
        """

        self.pending_events.append(event)

    def drain_events(self) -> list[Any]:
        """
        Return and clear the events emitted during this tick.
        """

        events = list(self.pending_events)
        self.pending_events.clear()
        return events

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
        self.pending_events.clear()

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