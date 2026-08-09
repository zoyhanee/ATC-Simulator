from __future__ import annotations

from abc import ABC, abstractmethod

from commands.base_command import BaseCommand
from runtime.observation import Observation


class BaseController(ABC):
    """
    Base interface for simulation controllers.
    """

    @abstractmethod
    def decide(
        self,
        observation: Observation,
    ) -> list[BaseCommand]:
        """
        Decide commands from the current observation.
        """
        raise NotImplementedError