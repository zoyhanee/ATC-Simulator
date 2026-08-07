from runtime.event_queue import EventQueue, ScheduledEvent


def test_push_event():
    queue = EventQueue()

    queue.push(
        ScheduledEvent(
            tick=5,
            event="A",
        )
    )

    assert len(queue) == 1


def test_pop_ready_event():
    queue = EventQueue()

    queue.push(
        ScheduledEvent(
            tick=2,
            event="A",
        )
    )

    queue.push(
        ScheduledEvent(
            tick=5,
            event="B",
        )
    )

    ready = queue.pop_ready(2)

    assert len(ready) == 1
    assert ready[0].event == "A"
    assert len(queue) == 1


def test_events_are_sorted_by_tick():
    queue = EventQueue()

    queue.push(ScheduledEvent(tick=10, event="C"))
    queue.push(ScheduledEvent(tick=2, event="A"))
    queue.push(ScheduledEvent(tick=5, event="B"))

    ready = queue.pop_ready(10)

    assert [e.event for e in ready] == [
        "A",
        "B",
        "C",
    ]


def test_same_tick_preserves_order():
    queue = EventQueue()

    queue.push(ScheduledEvent(tick=5, event="A"))
    queue.push(ScheduledEvent(tick=5, event="B"))
    queue.push(ScheduledEvent(tick=5, event="C"))

    ready = queue.pop_ready(5)

    assert [e.event for e in ready] == [
        "A",
        "B",
        "C",
    ]


def test_peek():
    queue = EventQueue()

    queue.push(ScheduledEvent(tick=3, event="A"))

    event = queue.peek()

    assert event is not None
    assert event.event == "A"