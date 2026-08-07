from runtime.event import BaseEvent
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


def test_create_engine() -> None:
    world = World()

    engine = SimulationEngine(world)

    assert engine.world is world
    assert engine.clock.tick == 0


def test_tick_advances_clock() -> None:
    world = World()

    engine = SimulationEngine(world)

    engine.tick()

    assert engine.clock.tick == 1


def test_ready_events_are_returned() -> None:
    world = World()

    engine = SimulationEngine(world)

    event = BaseEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    ready = engine.tick()

    assert len(ready) == 1
    assert ready[0] is event


def test_reset_engine() -> None:
    world = World()

    engine = SimulationEngine(world)

    engine.scheduler.schedule(
        BaseEvent(tick=1),
    )

    engine.tick()

    engine.reset()

    assert engine.clock.tick == 0
    assert engine.scheduler.empty()