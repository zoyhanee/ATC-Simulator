from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from knowledge.aircraft import Aircraft
from knowledge.location import Location
from runtime.world import World


@dataclass(slots=True)
class AltitudeCommand(BaseCommand):
    """
    Command that assigns a new altitude to an aircraft.
    """

    aircraft_id: UUID
    altitude: float

    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the altitude command.
        """

        if self.altitude < 0.0:
            raise ValueError(
                "Altitude must be non-negative."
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
        Apply the altitude command to the aircraft.
        """

        aircraft = world.get_entity(self.aircraft_id)

        if not isinstance(aircraft, Aircraft):
            return

        location = aircraft.state.location

        aircraft.state.location = Location(
            latitude=location.latitude,
            longitude=location.longitude,
            altitude=self.altitude,
        )