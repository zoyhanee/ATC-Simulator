from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from commands.base_command import BaseCommand
from runtime.observation import Observation


@dataclass(kw_only=True)
class BaseController(ABC):
    """
    Base interface for simulation controllers.
    """

    enabled: bool = True

    controlled_aircraft_ids: set[UUID] | None = None

    def controls_aircraft(
        self,
        aircraft_id: UUID,
    ) -> bool:
        """
        Return whether this controller controls the aircraft.
        """

        if self.controlled_aircraft_ids is None:
            return True

        return aircraft_id in self.controlled_aircraft_ids

    @abstractmethod
    def decide(
        self,
        observation: Observation,
    ) -> list[BaseCommand]:
        """
        Decide commands from the current observation.
        """
        raise NotImplementedError