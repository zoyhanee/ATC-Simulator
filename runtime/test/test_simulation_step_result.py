from commands.command_result import CommandResult
from runtime.event import BaseEvent
from runtime.simulation_step_result import SimulationStepResult


class DummyEvent(BaseEvent):
    pass


def test_create_step_result() -> None:
    result = SimulationStepResult(
        tick=1,
    )

    assert result.tick == 1
    assert result.events == []
    assert result.command_results == []


def test_step_result_stores_events() -> None:
    event = DummyEvent(tick=1)

    result = SimulationStepResult(
        tick=1,
        events=[event],
    )

    assert len(result.events) == 1
    assert result.events[0] is event


def test_step_result_stores_command_results() -> None:
    command_result = CommandResult(
        success=True,
        command=None,
        error=None,
    )

    result = SimulationStepResult(
        tick=1,
        command_results=[command_result],
    )

    assert len(result.command_results) == 1
    assert result.command_results[0] is command_result


def test_step_result_is_immutable() -> None:
    result = SimulationStepResult(
        tick=1,
    )

    try:
        result.tick = 2
    except AttributeError:
        pass
    else:
        raise AssertionError(
            "SimulationStepResult should be immutable."
        )