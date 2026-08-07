from runtime.event import BaseEvent
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


class DummyEvent(BaseEvent):
    pass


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

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    processed_events = engine.tick()

    assert len(processed_events) == 1
    assert processed_events[0] is event


def test_engine_processes_events() -> None:
    world = World()

    engine = SimulationEngine(world)

    received_world: World | None = None
    received_event: BaseEvent | None = None

    def handler(w: World, event: BaseEvent) -> None:
        nonlocal received_world, received_event

        received_world = w
        received_event = event

    engine.event_processor.register(
        DummyEvent,
        handler,
    )

    event = DummyEvent(tick=1)

    engine.scheduler.schedule(
        event,
        delay=1,
    )

    processed_events = engine.tick()

    assert len(processed_events) == 1
    assert processed_events[0] is event

    assert received_world is world
    assert received_event is event


def test_reset_engine() -> None:
    world = World()

    engine = SimulationEngine(world)

    engine.scheduler.schedule(
        DummyEvent(tick=1),
    )

    engine.tick()

    engine.reset()

    assert engine.clock.tick == 0
    assert engine.scheduler.empty()