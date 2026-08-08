from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID

from runtime.world import World


class BaseCommand(ABC):
    """
    Base class for all controller commands.
    """

    aircraft_id: UUID

    @abstractmethod
    def validate(
        self,
        world: World,
    ) -> None:
        """
        Validate the command before execution.

        Raises
        ------
        ValueError
            If the command is invalid.
        """

    @abstractmethod
    def execute(
        self,
        world: World,
    ) -> None:
        """
        Execute the command against the world.
        """