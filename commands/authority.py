from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(slots=True)
class ControlAuthority:
    """
    Represents controller authority over aircraft.
    """

    aircraft_ids: set[UUID]

    def has_control(
        self,
        aircraft_id: UUID,
    ) -> bool:
        return aircraft_id in self.aircraft_ids

    def grant(
        self,
        aircraft_id: UUID,
    ) -> None:
        self.aircraft_ids.add(aircraft_id)

    def revoke(
        self,
        aircraft_id: UUID,
    ) -> None:
        self.aircraft_ids.discard(aircraft_id)