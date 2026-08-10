from __future__ import annotations

from abc import ABC, abstractmethod

from runtime.world import World
from scenario.scenario_result import ScenarioResult


class BaseScenario(ABC):
    """
    Base class for simulation scenarios.

    A scenario defines how the world is initialized,
    updated, and evaluated.
    """

    @abstractmethod
    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Initialize the scenario.
        """
        raise NotImplementedError

    @abstractmethod
    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Update the scenario.
        """
        raise NotImplementedError

    @abstractmethod
    def completed(
        self,
        world: World,
    ) -> bool:
        """
        Return True when the scenario has completed.
        """
        raise NotImplementedError

    def result(
        self,
        world: World,
    ) -> ScenarioResult:
        """
        Return the current scenario result.

        The default implementation considers a completed
        scenario successful.
        """

        completed = self.completed(world)

        return ScenarioResult(
            completed=completed,
            success=completed,
        )