from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID


@dataclass(slots=True)
class ControlAuthority:
    """
    Manages controller authority over aircraft.
    """

    aircraft_ids: set[UUID] = field(
        default_factory=set,
    )

    def has_control(
        self,
        aircraft_id: UUID,
    ) -> bool:
        """
        Return True when the controller has authority
        over the specified aircraft.
        """

        return aircraft_id in self.aircraft_ids

    def grant(
        self,
        aircraft_id: UUID,
    ) -> None:
        """
        Grant controller authority over an aircraft.
        """

        self.aircraft_ids.add(aircraft_id)

    def revoke(
        self,
        aircraft_id: UUID,
    ) -> None:
        """
        Revoke controller authority over an aircraft.
        """

        self.aircraft_ids.discard(aircraft_id)