"""
The receiving side's gate (bus.gate, phase 0-6c5s): its readers of a gated
topic hand out only the messages the other side's markers counted.
"""

import pytest

from bus import InProcessBus, topics, v1
from bus.counting import CountingBus
from bus.gate import GatedBus


def coordination(value: float) -> v1.Coordination:
    return v1.Coordination(
        stamp=v1.Stamp(tick=1, time_s=1.0), kind=v1.CoordinationKind.CO_MOA_DELAY,
        origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 1", to_position="", callsign="",
        moa_id="MOA 1", base_id="", ssr_code=None, value=value, value2=None, text="", cleared=None, order=None,
    )


def control_input() -> v1.ControlInput:
    return v1.ControlInput(
        stamp=v1.Stamp(tick=1, time_s=1.0), input_id="i1", issuer="WAO1", origin=v1.Origin.ORIGIN_SIM,
        decision=[], commands=[], agent=None, decision_ref=None,
    )


def test_a_gated_reader_gets_only_what_a_marker_admitted() -> None:
    shared = InProcessBus()
    sim, core = CountingBus(shared), GatedBus(shared, topics.FROM_SIMULATOR)
    first, second = core.reader(topics.COORDINATION), core.reader(topics.COORDINATION)
    sim.publish(topics.COORDINATION, coordination(1.0))
    sim.publish(topics.COORDINATION, coordination(2.0))
    counted = sim.take_sent()
    sim.publish(topics.COORDINATION, coordination(3.0))       # the next marker's: held
    assert first.take() == [] and len(first) == 0
    core.admit(counted)
    assert len(first) == 2
    assert [m.value for m in first.take()] == [1.0, 2.0]
    assert [m.value for m in second.take()] == [1.0, 2.0]     # each reader gets them, as on the shared bus
    assert first.take() == []
    core.admit(sim.take_sent())
    assert [m.value for m in first.take()] == [3.0]


def test_other_topics_are_not_gated() -> None:
    shared = InProcessBus()
    core = GatedBus(shared, topics.FROM_SIMULATOR)
    inputs = core.reader(topics.CONTROL_INPUT)                # a console's, not the simulator's
    shared.publish(topics.CONTROL_INPUT, control_input())
    assert len(inputs.take()) == 1
    core.publish(topics.CONTROL_INPUT, control_input())       # publishing goes to the shared bus
    assert shared.published[topics.CONTROL_INPUT] == 2


def test_only_counted_topics_can_be_gated() -> None:
    with pytest.raises(ValueError):
        GatedBus(InProcessBus(), {topics.MOA_BOARD})
    with pytest.raises(ValueError):
        GatedBus(InProcessBus(), {topics.TIME})


class _Late:
    """
    An in-process bus that holds back the messages (as DDS may deliver them after the marker): until
    `release`, or until its readers were taken from `release_after` times (no thread, no race).
    """

    def __init__(self, release_after: int | None = None):
        self.bus = InProcessBus()
        self.held: list = []
        self.release_after = release_after
        self.takes = 0

    def reader(self, topic):
        reader, late = self.bus.reader(topic), self

        class _Reader:
            def take(self):
                late.takes += 1
                if late.release_after is not None and late.takes >= late.release_after:
                    late.release()
                return reader.take()

        return _Reader()

    def publish(self, topic, message):
        self.held.append((topic, message))

    def release(self):
        for topic, message in self.held:
            self.bus.publish(topic, message)
        self.held.clear()


def test_admit_waits_for_the_counted_messages() -> None:
    shared = _Late()
    sim, core = CountingBus(shared), GatedBus(shared, topics.FROM_SIMULATOR)
    reader = core.reader(topics.COORDINATION)
    sim.publish(topics.COORDINATION, coordination(1.0))
    counted = sim.take_sent()
    with pytest.raises(TimeoutError):
        core.admit(counted, timeout_s=0.05)
    assert reader.take() == []                    # a timed-out admit releases nothing; it can be repeated
    shared.release()
    core.admit(counted, timeout_s=2.0)
    assert [m.value for m in reader.take()] == [1.0]
    # messages that arrive while admit waits
    shared = _Late(release_after=3)
    sim, core = CountingBus(shared), GatedBus(shared, topics.FROM_SIMULATOR)
    reader = core.reader(topics.COORDINATION)
    sim.publish(topics.COORDINATION, coordination(2.0))
    core.admit(sim.take_sent(), timeout_s=2.0)
    assert shared.takes == 3 and [m.value for m in reader.take()] == [2.0]


def test_drop_held_and_close() -> None:
    shared = InProcessBus()
    sim, core = CountingBus(shared), GatedBus(shared, topics.FROM_SIMULATOR)
    kept, closed = core.reader(topics.COORDINATION), core.reader(topics.COORDINATION)
    sim.publish(topics.COORDINATION, coordination(1.0))
    core.admit(sim.take_sent())
    core.drop_held()                              # the session ended: what was held and admitted goes
    assert kept.take() == []
    closed.close()                                # a closed reader is no longer waited for
    sim.publish(topics.COORDINATION, coordination(2.0))
    core.admit(sim.take_sent(), timeout_s=0.5)
    assert [m.value for m in kept.take()] == [2.0]


def test_an_early_gate_reads_each_gated_topic_from_its_making() -> None:
    shared = InProcessBus()
    sim, core = CountingBus(shared), GatedBus(shared, topics.FROM_SIMULATOR, early=True)
    sim.publish(topics.COORDINATION, coordination(1.0))        # before any gated reader: the gate's own reader has it
    sim.take_sent()
    first = core.reader(topics.COORDINATION)                    # a reader gets what comes from its making on
    sim.publish(topics.COORDINATION, coordination(2.0))
    core.admit(sim.take_sent())
    second = core.reader(topics.COORDINATION)                   # made right after a marker
    sim.publish(topics.COORDINATION, coordination(3.0))
    core.admit(sim.take_sent())
    assert [m.value for m in first.take()] == [2.0, 3.0]
    assert [m.value for m in second.take()] == [3.0]
    assert core.reader(topics.EVENTS).take() == []              # other topics go to the shared bus
    first.close()
    sim.publish(topics.COORDINATION, coordination(4.0))
    core.admit(sim.take_sent(), timeout_s=0.5)
    assert [m.value for m in second.take()] == [4.0]
    core.wait_for_writers(timeout_s=0.1)                        # (an in-process bus has nothing to find)
    core.close_sources()                                        # the side ends: nothing more comes
    sim.publish(topics.COORDINATION, coordination(5.0))
    assert second.take() == [] and shared.has_readers(topics.COORDINATION) is False
