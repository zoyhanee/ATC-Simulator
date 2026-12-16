from __future__ import annotations

from dataclasses import dataclass
from typing import Callable
from uuid import UUID


@dataclass(slots=True)
class Ownership:
    owner: str
    offered_to: str | None = None
    offered_at: float | None = None


class HandoffManager:
    """
    Track ownership / transfer of control state machine.

        OWNED(owner) --offer--> OFFERED(owner -> to) --accept--> OWNED(to)

    The `on_change(aircraft_id, new_owner)` callback lets the engine
    keep the trainee/agent ControlAuthority in sync.
    """

    def __init__(
        self,
        on_change: Callable[[UUID, str], None] | None = None,
    ) -> None:
        self._records: dict[UUID, Ownership] = {}
        self._on_change = on_change

    def set_callback(self, on_change: Callable[[UUID, str], None]) -> None:
        self._on_change = on_change

    def assign(self, aircraft_id: UUID, owner: str) -> None:
        self._records[aircraft_id] = Ownership(owner=owner)
        if self._on_change:
            self._on_change(aircraft_id, owner)

    def owners(self) -> dict[UUID, str]:
        """Current owner of every flight under hand-off management."""
        return {aircraft_id: record.owner for aircraft_id, record in self._records.items()}

    def records(self) -> dict[UUID, Ownership]:
        """A copy of every hand-off record (the simulator's copy of the core's state, phase 0-6c2)."""
        return {aircraft_id: Ownership(r.owner, r.offered_to, r.offered_at) for aircraft_id, r in self._records.items()}

    def owner(self, aircraft_id: UUID) -> str | None:
        record = self._records.get(aircraft_id)
        return record.owner if record else None

    def offered_to(self, aircraft_id: UUID) -> str | None:
        record = self._records.get(aircraft_id)
        return record.offered_to if record else None

    def offered_at(self, aircraft_id: UUID) -> float | None:
        record = self._records.get(aircraft_id)
        return record.offered_at if record else None

    def offer(
        self,
        aircraft_id: UUID,
        from_position: str,
        to_position: str,
        time: float,
    ) -> None:
        record = self._records.get(aircraft_id)
        if record is None or record.owner != from_position:
            raise PermissionError(
                f"{from_position} does not own the aircraft."
            )
        if to_position == from_position:
            raise ValueError("Cannot hand off to the same position.")
        record.offered_to = to_position
        record.offered_at = time

    def cancel_offer(self, aircraft_id: UUID) -> None:
        record = self._records.get(aircraft_id)
        if record:
            record.offered_to = None
            record.offered_at = None

    def accept(self, aircraft_id: UUID, by_position: str) -> str:
        """
        Accept a pending hand-off. Returns the previous owner.
        """

        record = self._records.get(aircraft_id)
        if record is None or record.offered_to != by_position:
            raise PermissionError(
                f"No hand-off offered to {by_position}."
            )
        previous = record.owner
        self._records[aircraft_id] = Ownership(owner=by_position)
        if self._on_change:
            self._on_change(aircraft_id, by_position)
        return previous

    def remove(self, aircraft_id: UUID) -> None:
        self._records.pop(aircraft_id, None)

    def pending_for(self, position: str) -> list[UUID]:
        return [
            aircraft_id
            for aircraft_id, record in self._records.items()
            if record.offered_to == position
        ]

    def owned_by(self, position: str) -> list[UUID]:
        return [
            aircraft_id
            for aircraft_id, record in self._records.items()
            if record.owner == position
        ]
