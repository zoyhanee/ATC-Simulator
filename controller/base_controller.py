from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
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

    # Decisions (runtime.decision.Decision) made in the last decide();
    # collected by the ControllerRunner and recorded as events.
    decisions: list = field(default_factory=list)

    def drain_decisions(self) -> list:
        decisions = list(self.decisions)
        self.decisions.clear()
        return decisions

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