from runtime.simulation_result import SimulationResult
from scenario.scenario_result import ScenarioResult


def test_simulation_result_can_be_created() -> None:
    scenario_result = ScenarioResult(
        completed=True,
        success=True,
    )

    result = SimulationResult(
        final_score=950.0,
        scenario_result=scenario_result,
    )

    assert result.completed is True
    assert result.success is True
    assert result.final_score == 950.0
    assert result.scenario_result == scenario_result
    assert result.reason is None


def test_simulation_result_can_contain_failure_reason() -> None:
    scenario_result = ScenarioResult(
        completed=True,
        success=False,
        reason="Scenario failed.",
    )

    result = SimulationResult(
        final_score=500.0,
        scenario_result=scenario_result,
    )

    assert result.completed is True
    assert result.success is False
    assert result.final_score == 500.0
    assert result.reason == "Scenario failed."