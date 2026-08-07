from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.world import World


class DummyEvent(BaseEvent):
    pass


def test_register_and_process_event() -> None:
    world = World()
    processor = EventProcessor(world)

    received_world = None
    received_event = None

    def handler(w: World, event: BaseEvent) -> None:
        nonlocal received_world, received_event
        received_world = w
        received_event = event

    event = DummyEvent(tick=0)

    processor.register(DummyEvent, handler)

    handled = processor.process(event)

    assert handled is True
    assert received_world is world
    assert received_event is event


def test_unknown_event_returns_false() -> None:
    world = World()
    processor = EventProcessor(world)

    handled = processor.process(DummyEvent(tick=0))

    assert handled is False


def test_unregister_handler() -> None:
    world = World()
    processor = EventProcessor(world)

    processor.register(DummyEvent, lambda w, e: None)

    assert processor.has_handler(DummyEvent)

    processor.unregister(DummyEvent)

    assert not processor.has_handler(DummyEvent)


def test_clear_handlers() -> None:
    world = World()
    processor = EventProcessor(world)

    processor.register(DummyEvent, lambda w, e: None)

    processor.clear()

    assert len(processor) == 0