import pytest

from bus import InProcessBus, topics, v1


def moa(moa_id: str, occupant: str | None = None) -> v1.MoaState:
    return v1.MoaState(moa_id=moa_id, active=True, occupant=occupant, expected_release_s=None, reserved_by=[])


def test_readers_get_messages_in_publish_order_after_they_subscribe() -> None:
    bus = InProcessBus()
    bus.publish(topics.MOA_BOARD, moa("MOA 1"))            # before any reader: latched (0-5a), its last sample comes first
    bus.publish(topics.MOA_BOARD, moa("MOA 1", "FALCON A"))
    reader = bus.reader(topics.MOA_BOARD)
    for name in ("MOA 2", "MOA 3", "MOA 4"):
        bus.publish(topics.MOA_BOARD, moa(name))
    assert [(m.moa_id, m.occupant) for m in reader.take()] == [
        ("MOA 1", "FALCON A"), ("MOA 2", None), ("MOA 3", None), ("MOA 4", None)]
    assert reader.take() == []
    assert bus.published[topics.MOA_BOARD] == 5


def test_every_reader_gets_its_own_deserialised_copy() -> None:
    bus = InProcessBus()
    a, b = bus.reader(topics.MOA_BOARD), bus.reader(topics.MOA_BOARD)
    sent = moa("MOA 10", "FALCON A")
    bus.publish(topics.MOA_BOARD, sent)
    (got_a,), (got_b,) = a.take(), b.take()
    assert got_a == got_b == sent
    assert got_a is not sent and got_a is not got_b
    got_a.reserved_by.append("X")
    assert got_b.reserved_by == []


def test_topic_type_is_checked() -> None:
    bus = InProcessBus()
    with pytest.raises(TypeError):
        bus.publish(topics.PLOTS, moa("MOA 1"))
    with pytest.raises(KeyError):
        bus.reader("no_such_topic")


def test_every_topic_has_a_generated_type() -> None:
    names = [v for k, v in vars(topics).items() if k.isupper() and isinstance(v, str)]
    assert sorted(names) == sorted(topics.TYPES)
    assert all(name.startswith("atc_v1_") for name in names)


def test_clear_drops_undelivered_messages() -> None:
    bus = InProcessBus()
    reader = bus.reader(topics.MOA_BOARD)
    bus.publish(topics.MOA_BOARD, moa("MOA 1"))
    bus.clear()
    assert reader.take() == []
