from scenario.scenario_result import ScenarioResult


def test_incomplete_scenario_result() -> None:
    result = ScenarioResult(
        completed=False,
        success=False,
    )

    assert result.completed is False
    assert result.success is False
    assert result.reason is None


def test_successful_scenario_result() -> None:
    result = ScenarioResult(
        completed=True,
        success=True,
        reason="All aircraft arrived.",
    )

    assert result.completed is True
    assert result.success is True
    assert result.reason == "All aircraft arrived."