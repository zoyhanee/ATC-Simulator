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
        Apply the vertical speed command to the aircraft.
        """

        aircraft = world.get_entity(self.aircraft_id)

        if not isinstance(aircraft, Aircraft):
            return

        aircraft.state.vertical_speed = self.vertical_speed