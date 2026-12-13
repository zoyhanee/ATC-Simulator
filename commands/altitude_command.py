from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from sim import pilot  # the pseudo-pilot flies cleared commands (slice B)
from runtime.world import World


@dataclass(slots=True)
class AltitudeCommand(BaseCommand):
    """
    Climb / descend and maintain an altitude (cleared level, ft).
    """

    aircraft_id: UUID
    altitude: float
    issuer: str | None = None

    def validate(
        self,
        world: World,
    ) -> None:
        if self.altitude < 0.0:
            raise ValueError(
                "Altitude must be non-negative."
            )

        aircraft = self.require_aircraft(world)

        ceiling = aircraft.performance.service_ceiling_ft

        if self.altitude > ceiling:
            raise ValueError(
                f"Altitude exceeds service ceiling ({ceiling:.0f} ft)."
            )

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        pilot.climb_descend(aircraft, self.altitude)
