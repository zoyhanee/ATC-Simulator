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

        self.require_aircraft(world)


    def execute(
        self,
        world: World,
    ) -> None:
        """
        Apply the altitude command to the aircraft.
        """

        aircraft = self.get_aircraft(world)

        if aircraft is None:
            return 
        
        location = aircraft.state.location

        aircraft.state.location = Location(
            latitude=location.latitude,
            longitude=location.longitude,
            altitude=self.altitude,
        )