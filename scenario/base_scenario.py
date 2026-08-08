from __future__ import annotations

from abc import ABC, abstractmethod

from runtime.world import World


class BaseScenario(ABC):
    """
    Defines the lifecycle of a simulation scenario.

    A scenario is responsible for configuring the simulation world,
    spawning aircraft, managing mission progress, and determining
    when the simulation has completed.
    """

    @abstractmethod
    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Initialize the scenario before the simulation starts.
        """

    @abstractmethod
    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Update the scenario during each simulation tick.
        """

    @abstractmethod
    def completed(
        self,
        world: World,
    ) -> bool:
        """
        Return True when the scenario has finished.
        """