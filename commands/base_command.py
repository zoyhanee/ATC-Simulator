from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from knowledge.aircraft import Aircraft
from runtime.world import World


class BaseCommand(ABC):
    """
    Base class for all controller commands.
    """

    aircraft_id: UUID

    def get_aircraft(
        self,
        world: World,
    ) -> Aircraft | None:
        """
        Return the target aircraft when it exists.
        """

        entity = world.get_entity(
            self.aircraft_id,
        )

        if not isinstance(entity, Aircraft):
            return None

        return entity

    def require_aircraft(
        self,
        world: World,
    ) -> Aircraft:
        """
        Return the target aircraft.

        Raises
        ------
        ValueError
            If the target does not exist or is not an aircraft.
        """

        entity = world.get_entity(
            self.aircraft_id,
        )

        if entity is None:
            raise ValueError(
                "Aircraft does not exist."
            )

        if not isinstance(entity, Aircraft):
            raise ValueError(
                "Command target is not an aircraft."
            )

        return entity

    @abstractmethod
    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the command before execution.
        """

    @abstractmethod
    def execute(
        self,
        world: World,
    ) -> None:
        """
        Execute the command against the world.
        """