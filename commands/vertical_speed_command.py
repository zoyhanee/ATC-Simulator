from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.aircraft import Aircraft
from runtime.world import World


@dataclass(slots=True)
class VerticalSpeedCommand(BaseCommand):
    """
    Command that assigns a new vertical speed to an aircraft.
    """

    aircraft_id: UUID
    vertical_speed: float

    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the vertical speed command.
        """

        self.require_aircraft(world)


    def execute(
        self,
        world: World,
    ) -> None:
        """
        Apply the vertical speed command to the aircraft.
        """

        aircraft = self.get_aircraft(world)
        
        if aircraft is None:
            return

        aircraft.state.vertical_speed = self.vertical_speed