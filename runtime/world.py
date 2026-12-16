from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from knowledge.aircraft import Aircraft
from knowledge.base_entity import BaseEntity
from runtime.entity_catalog import EntityCatalog
from runtime.relationships import CoreRelationships, TruthRelationships
from runtime.world_state import WorldState


@dataclass(slots=True)
class World:
    """
    Represents the complete simulation world.

    The world owns every simulation entity and the WorldState
    (all entity states). Entities carry identity only: adding an
    aircraft hands its state to `world.state`.
    """

    entities: dict[UUID, BaseEntity] = field(default_factory=dict)

    environment: Any | None = None

    state: WorldState = field(default_factory=WorldState)

    metadata: dict[str, Any] = field(default_factory=dict)

    # The core's operational context (operations.operations.Operations):
    # airspace, sorties, MOA board, handoffs. Set on the core's world by
    # runtime.core_engine.CoreEngine.open_session (phase 0-6c5b).
    operations: Any | None = None

    # Non-track entities (airports, airspace, controllers, agents,
    # flights ...) and the relationships between entities: what the core
    # knows and what only the simulated world shows (runtime.relationships)
    catalog: EntityCatalog = field(default_factory=EntityCatalog)
    relationships: CoreRelationships = field(default_factory=CoreRelationships)
    truth_relationships: TruthRelationships = field(default_factory=TruthRelationships)

    # Domain events emitted during the current tick (the core's world's:
    # drained by the SimulationEngine into the SimulationStepResult).
    pending_events: list[Any] = field(default_factory=list)

    _event_tick: int = -1
    _event_seq: int = 0

    def emit(self, event: Any) -> Any:
        """
        Emit a domain event for the current tick. Domain events get a
        deterministic id "<tick>.<n>" (same scenario, seed and
        commands -> same ids).
        """

        if hasattr(event, "id") and not getattr(event, "id", ""):
            tick = getattr(event, "tick", 0)
            if tick != self._event_tick:
                self._event_tick, self._event_seq = tick, 0
            self._event_seq += 1
            event.id = f"{tick}.{self._event_seq}"
        self.pending_events.append(event)
        return event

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
        attach = getattr(entity, "attach_state", None)
        if callable(attach):
            attach(self.state)

    def remove_entity(
        self,
        entity_id: UUID,
    ) -> None:
        """
        Remove an entity from the world.
        """

        entity = self.entities.pop(entity_id, None)
        detach = getattr(entity, "detach_state", None)
        if callable(detach):
            detach()

    def get_entity(
        self,
        entity_id: UUID,
    ) -> BaseEntity | None:
        """
        Return an entity by its identifier.
        """

        return self.entities.get(entity_id)

    def state_of(self, entity_id: UUID):
        """State of an entity (owned by the WorldState)."""
        return self.state.entity_states.get(entity_id)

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

        for entity in list(self.entities.values()):
            detach = getattr(entity, "detach_state", None)
            if callable(detach):
                detach()
        self.entities.clear()
        self.state.entity_states.clear()
        self.pending_events.clear()
        self.catalog.clear()
        self.relationships.clear()
        self.truth_relationships.clear()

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