from __future__ import annotations

from abc import ABC, abstractmethod

from runtime.world import World
from scenario.scenario_result import ScenarioResult


class BaseScenario(ABC):
    """
    Base class for simulation scenarios.
    """

    @abstractmethod
    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Initialize the scenario before simulation starts.
        """
        raise NotImplementedError

    @abstractmethod
    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Update the scenario for one simulation tick.
        """
        raise NotImplementedError

    @abstractmethod
    def completed(
        self,
        world: World,
    ) -> bool:
        """
        Return True when the scenario is completed.
        """
        raise NotImplementedError

    @abstractmethod
    def reset(
        self,
        world: World,
    ) -> None:
        """
        Reset the scenario to its initial state.
        """
        raise NotImplementedError

    def bind_simulator(
        self,
        operations,
    ) -> None:
        """
        The simulator's operations of the session that just started
        (sim.operations.SimulatedOperations, built from the scenario's
        plan): a scenario that judges its result from the flights' state
        reads it there, the simulator's copy of the core's state (phase
        0-6c4a): the scenario then judges the session of the engine that
        bound it last, whatever world it is given. Nothing by default.
        """

    def result(
        self,
        world: World,
    ) -> ScenarioResult:
        """
        Return the current scenario result.
        """

        completed = self.completed(world)

        return ScenarioResult(
            completed=completed,
            success=completed,
            reason=self.failure_reason(world),
        )

    def failure_reason(
        self,
        world: World,
    ) -> str | None:
        """
        Return the current failure reason.
        """

        if self.completed(world):
            return None

        return "Aircraft has not arrived."