from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.nav_mode import NavMode
from runtime.world import World


@dataclass(slots=True)
class HeadingCommand(BaseCommand):
    """
    Radar vector: fly heading, optionally with a turn direction.

    Puts the aircraft in HEADING mode, so it stops following its
    navigation until a DirectTo / ResumeNavigation command.
    """

    aircraft_id: UUID
    heading: float
    turn_direction: str | None = None
    issuer: str | None = None

    def validate(
        self,
        world: World,
    ) -> None:
        if not 0.0 <= self.heading < 360.0:
            raise ValueError(
                "Heading must be in the range [0, 360)."
            )

        if self.turn_direction not in (None, "L", "R"):
            raise ValueError(
                "Turn direction must be 'L', 'R' or None."
            )

        self.require_aircraft(world)

    def execute(
        self,
        world: World,
    ) -> None:
        aircraft = self.get_aircraft(world)

        if aircraft is None:
            return

        aircraft.nav_mode = NavMode.HEADING
        aircraft.holding = None
        aircraft.state.target_heading = self.heading
        aircraft.state.turn_direction = self.turn_direction
