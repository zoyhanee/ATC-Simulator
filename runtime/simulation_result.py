from __future__ import annotations

from dataclasses import dataclass

from scenario.scenario_result import ScenarioResult


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """
    Final result produced by a completed simulation.
    """

    final_score: float
    scenario_result: ScenarioResult | None = None

    @property
    def completed(self) -> bool:
        """
        Return whether the simulation scenario is completed.
        """

        if self.scenario_result is None:
            return False

        return self.scenario_result.completed

    @property
    def success(self) -> bool:
        """
        Return whether the simulation scenario was successful.
        """

        if self.scenario_result is None:
            return False

        return self.scenario_result.success

    @property
    def reason(self) -> str | None:
        """
        Return the scenario result reason.
        """

        if self.scenario_result is None:
            return None

        return self.scenario_result.reason                                                                              