from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.aircraft import Aircraft
from runtime.world import World


@dataclass(slots=True)
class HeadingCommand(BaseCommand):
    """
    Command that assigns a new heading to an aircraft.
    """

    aircraft_id: UUID
    heading: float

    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the heading command.
        """

        if not 0.0 <= self.heading < 360.0:
            raise ValueError(
                "Heading must be in the range [0, 360)."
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
        Apply the heading command to the aircraft.
        """

        aircraft = world.get_entity(self.aircraft_id)

        if not isinstance(aircraft, Aircraft):
            return

        aircraft.state.heading = self.heading