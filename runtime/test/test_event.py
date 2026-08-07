from runtime.event import BaseEvent


def test_create_event():
    event = BaseEvent(tick=10)

    assert event.tick == 10
    assert event.event_type == "BaseEvent"


def test_event_has_uuid():
    event = BaseEvent(tick=0)

    assert event.event_id is not None


def test_event_has_timestamp():
    event = BaseEvent(tick=0)

    assert event.created_at is not None


def test_event_metadata():
    event = BaseEvent(
        tick=0,
        metadata={
            "airport": "RKSI",
        },
    )

    assert event.metadata["airport"] == "RKSI"