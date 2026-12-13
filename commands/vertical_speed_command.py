from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from sim import pilot  # the pseudo-pilot flies cleared commands (slice B)
from runtime.world import World


@dataclass(slots=True)
class VerticalSpeedCommand(BaseCommand):
    """
    Assign a vertical speed (ft/min). Cancels the cleared level so
    the aircraft keeps the vertical speed until a new altitude is
    assigned.
    """

    aircraft_id: UUID
    vertical_speed: float
    issuer: str | None = None

    def validate(
        self,
        world: World,
    ) -> None:
        self.require_aircraft(world)

    def execute(self, world: World) -> None:
        aircraft = self.get_aircraft(world)
        if aircraft is None:
            return
        pilot.assign_vertical_speed(aircraft, self.vertical_speed)
