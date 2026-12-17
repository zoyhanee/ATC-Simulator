"""
Lockstep between two processes (phase 0-2 slice F1): the simulator
closes each tick's inputs, a core process takes exactly those inputs,
and the simulator does not go on before the core has finished the tick.
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("cyclonedds")

from bus import topics, v1  # noqa: E402
from bus.dds import DdsBus  # noqa: E402
from bus.lockstep import LockstepSimulator, wait_for_readers  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TICKS = 200


def test_core_process_finishes_each_tick_before_the_next() -> None:
    bus = DdsBus()
    sim = LockstepSimulator(bus, [topics.EVENTS])
    core = subprocess.Popen(
        [sys.executable, "-m", "bus.lockstep", "core", "--partition", bus.partition, "--ticks", str(TICKS)],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    try:
        wait_for_readers(bus, topics.TIME)
        wait_for_readers(bus, topics.COORDINATION)
        start = time.perf_counter()
        for tick in range(1, TICKS + 1):
            for k in range(tick % 3):                               # 0..2 inputs per tick
                sim.publish(topics.COORDINATION, v1.Coordination(
                    stamp=v1.Stamp(tick=tick, time_s=float(tick)), kind=v1.CoordinationKind.CO_MOA_DELAY,
                    origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 10", to_position="", callsign="X",
                    moa_id="MOA 10", base_id="", ssr_code=None, value=tick * 10.0 + k, value2=None, text="",
                    cleared=None, order=None,
                ))
            sim.input_complete(tick, float(tick))
            outputs = sim.wait_done(tick)
            (report,) = outputs[topics.EVENTS]
            assert report.stamp.tick == tick
            assert json.loads(report.data_json)["values"] == [tick * 10.0 + k for k in range(tick % 3)]
        per_tick_ms = (time.perf_counter() - start) / TICKS * 1000.0
        print(f"lockstep round trip: {per_tick_ms:.2f} ms per tick")
        assert per_tick_ms < 50.0
        assert core.wait(timeout=10) == 0
    finally:
        if core.poll() is None:
            core.kill()


def test_core_keeps_inputs_of_a_later_tick() -> None:
    """A simulator running ahead (two ticks closed) must not hand tick 2's input to tick 1."""
    from bus import InProcessBus, topics, v1
    from bus.lockstep import LockstepCore, LockstepSimulator

    bus = InProcessBus()
    core = LockstepCore(bus, [topics.COORDINATION])
    sim = LockstepSimulator(bus)

    def coordination(tick):
        return v1.Coordination(
            stamp=v1.Stamp(tick=tick, time_s=float(tick)), kind=v1.CoordinationKind.CO_MOA_DELAY,
            origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 1", to_position="", callsign="",
            moa_id="MOA 1", base_id="", ssr_code=None, value=float(tick), value2=None, text="", cleared=None,
            order=None,
        )

    for tick in (1, 2):
        sim.publish(topics.COORDINATION, coordination(tick))
        sim.input_complete(tick, float(tick))
    tick, _t, inputs = core.next_tick(timeout_s=1.0)
    assert tick == 1 and [m.value for m in inputs[topics.COORDINATION]] == [1.0]
    tick, _t, inputs = core.next_tick(timeout_s=1.0)
    assert tick == 2 and [m.value for m in inputs[topics.COORDINATION]] == [2.0]


class _InputsLate:
    """An in-process bus that delivers the TIME markers at once and holds back the other topics (as DDS may)."""

    def __init__(self):
        from bus import InProcessBus

        self.bus = InProcessBus()
        self.held: list = []

    def reader(self, topic):
        return self.bus.reader(topic)

    def publish(self, topic, message):
        if topic == topics.TIME:
            self.bus.publish(topic, message)
        else:
            self.held.append((topic, message))

    def release(self):
        for topic, message in self.held:
            self.bus.publish(topic, message)
        self.held.clear()


def test_a_marker_ahead_of_its_inputs_waits_for_them() -> None:
    """Phase 0-6c3b1: DDS does not order topics against each other; the marker counts the inputs to wait for."""
    from bus.lockstep import LockstepCore, LockstepSimulator

    bus = _InputsLate()
    core = LockstepCore(bus, [topics.COORDINATION, topics.PLOTS])
    sim = LockstepSimulator(bus, [topics.EVENTS])
    for value in (1.0, 2.0):
        sim.publish(topics.COORDINATION, v1.Coordination(
            stamp=v1.Stamp(tick=1, time_s=1.0), kind=v1.CoordinationKind.CO_MOA_DELAY,
            origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 1", to_position="", callsign="",
            moa_id="MOA 1", base_id="", ssr_code=None, value=value, value2=None, text="", cleared=None, order=None,
        ))
    markers = bus.reader(topics.TIME)
    sim.input_complete(1, 1.0)
    (marker,) = markers.take()
    assert [(entry.topic, entry.count) for entry in marker.sent] == [(topics.COORDINATION, 2)]
    threading.Timer(0.05, bus.release).start()      # the inputs arrive after the marker
    tick, _t, inputs = core.next_tick(timeout_s=2.0)
    assert tick == 1
    assert [m.value for m in inputs[topics.COORDINATION]] == [1.0, 2.0] and inputs[topics.PLOTS] == []


def _event(tick: int) -> v1.Event:
    return v1.Event(stamp=v1.Stamp(tick=tick, time_s=float(tick)), event_id=f"{tick}.1", kind="LOCKSTEP_TICK",
                    category=v1.EventCategory.EC_LIFECYCLE, source="core", target="", cause="", data_json="{}",
                    order=None)


def test_a_retry_after_a_timeout_gets_the_same_tick() -> None:
    """The marker stays first in line while its outputs are on the way, so waiting again finds it."""
    from bus.lockstep import LockstepCore, LockstepSimulator

    bus = _InputsLate()
    core = LockstepCore(bus, [])
    sim = LockstepSimulator(bus, [topics.EVENTS])
    core.publish(topics.EVENTS, _event(1))
    core.done(1, 1.0)
    with pytest.raises(TimeoutError):
        sim.wait_done(1, timeout_s=0.05)
    bus.release()
    (event,) = sim.wait_done(1, timeout_s=1.0)[topics.EVENTS]
    assert event.stamp.tick == 1


def test_a_tick_not_waited_for_is_dropped_with_its_outputs() -> None:
    from bus import InProcessBus
    from bus.lockstep import LockstepCore, LockstepSimulator

    bus = InProcessBus()
    core = LockstepCore(bus, [])
    sim = LockstepSimulator(bus, [topics.EVENTS])
    for tick in (1, 2):
        core.publish(topics.EVENTS, _event(tick))
        core.done(tick, float(tick))
    (event,) = sim.wait_done(2, timeout_s=1.0)[topics.EVENTS]
    assert event.stamp.tick == 2


def test_keyed_topics_are_not_counted() -> None:
    from bus import InProcessBus
    from bus.lockstep import LockstepSimulator

    with pytest.raises(ValueError, match="keyed"):
        LockstepSimulator(InProcessBus(), [topics.FLIGHT_STRIPS])


def test_keyed_topics_match_the_dds_qos() -> None:
    from bus.dds import QOS_TABLE

    assert topics.KEYED == {topic for topic, qos in QOS_TABLE.items() if qos[3]}


def test_a_side_counts_its_unkeyed_messages_until_its_marker() -> None:
    from bus.counting import CountingBus

    class Shared:
        def __init__(self) -> None:
            self.published, self.disposed = [], []

        def publish(self, topic, message) -> None:
            self.published.append(topic)

        def dispose(self, topic, message) -> None:
            self.disposed.append(topic)

    shared = Shared()
    side = CountingBus(shared)
    # STCA keyed, TIME the markers; SESSION keyed but announced (0-6c5w)
    for topic in (topics.EVENTS, topics.EVENTS, topics.STCA, topics.TIME, topics.SESSION):
        side.publish(topic, None)
    side.dispose(topics.STCA, None)
    side.dispose(topics.SESSION, None)
    assert shared.published == [topics.EVENTS, topics.EVENTS, topics.STCA, topics.TIME, topics.SESSION]
    assert shared.disposed == [topics.STCA, topics.SESSION]    # delegated to the shared bus, not counted
    assert side.pending() == {topics.EVENTS: 2, topics.SESSION: 1}
    assert [(entry.topic, entry.count) for entry in side.take_sent()] == [(topics.EVENTS, 2), (topics.SESSION, 1)]
    assert side.take_sent() == []
