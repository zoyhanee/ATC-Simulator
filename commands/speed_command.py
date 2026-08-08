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

        entity = world.get_entity(self.aircraft_id)

        if entity is None:
            raise ValueError(
                "Aircraft does not exist."
            )

        if not isinstance(entity, Aircraft):
            raise ValueError(
                "Command target is not an aircraft."
            )

    def execute(
        self,
        world: World,
    ) -> None:
        """
        Apply the speed command to the aircraft.
        """

        aircraft = world.get_entity(self.aircraft_id)

        if not isinstance(aircraft, Aircraft):
            return

        aircraft.state.ground_speed = self.ground_speed