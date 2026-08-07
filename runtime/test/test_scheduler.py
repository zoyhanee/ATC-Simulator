import pytest

from runtime.clock import SimulationClock
from runtime.scheduler import Scheduler


def test_schedule_immediate_event() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    scheduler.schedule("A")

    ready = scheduler.pop_ready_events()

    assert len(ready) == 1
    assert ready[0].event == "A"


def test_schedule_delayed_event() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    scheduler.schedule("A", delay=5)

    assert scheduler.pop_ready_events() == []

    for _ in range(5):
        clock.advance()

    ready = scheduler.pop_ready_events()

    assert len(ready) == 1
    assert ready[0].event == "A"


def test_schedule_absolute_tick() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    scheduler.schedule(
        "A",
        execute_tick=10,
    )

    for _ in range(10):
        clock.advance()

    ready = scheduler.pop_ready_events()

    assert len(ready) == 1
    assert ready[0].event == "A"


def test_schedule_multiple_events() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    scheduler.schedule("A", delay=5)
    scheduler.schedule("B", delay=2)
    scheduler.schedule("C", delay=8)

    for _ in range(2):
        clock.advance()

    ready = scheduler.pop_ready_events()

    assert len(ready) == 1
    assert ready[0].event == "B"


def test_scheduler_clear() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    scheduler.schedule("A")
    scheduler.schedule("B")

    scheduler.clear()

    assert scheduler.empty()


def test_scheduler_length() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    assert len(scheduler) == 0

    scheduler.schedule("A")
    scheduler.schedule("B")

    assert len(scheduler) == 2


def test_schedule_invalid_arguments() -> None:
    clock = SimulationClock()
    scheduler = Scheduler(clock)

    with pytest.raises(ValueError):
        scheduler.schedule(
            "A",
            delay=5,
            execute_tick=10,
        )