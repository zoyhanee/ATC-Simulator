from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.aircraft import Aircraft
from runtime.world import World


@dataclass(slots=True)
class SpeedCommand(BaseCommand):
    """
    Command that assigns a new ground speed to an aircraft.
    """

    aircraft_id: UUID
    ground_speed: float

    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the speed command.
        """

        if self.ground_speed < 0.0:
            raise ValueError(
                "Ground speed must be non-negative."
            )

        self.require_aircraft(world)


    def execute(
        self,
        world: World,
    ) -> None:
        """
        Apply the speed command to the aircraft.
        """

        aircraft = self.get_aircraft(world)
        
        if aircraft is None:
            return

        aircraft.state.ground_speed = self.ground_speed