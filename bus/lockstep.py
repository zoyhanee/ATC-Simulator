"""
Lockstep time protocol between the simulator and the core
(phase 0-2 slice F1; interfaces/README.md "lockstep").

    simulator                                core
    ---------                                ----
    inputs of tick N (plots, coordination, ...)
    TimeSync(N, PHASE_INPUT_COMPLETE,  ────▶ take the inputs of tick N,
             sent = messages per topic)      process tick N
                                      ◀──── outputs of tick N (events, ...)
                                      ◀──── TimeSync(N, PHASE_TICK_DONE, sent)
    tick N+1 ...

The engine's tick has two round trips (user decision "왕복 두 번"): the
markers PHASE_COMMANDS_DONE (core) and PHASE_FLIGHT_DONE (simulator)
between them (phase 0-6c5l), and what the simulator sends between ticks
(session start, the instructor's input) has a round trip of its own,
PHASE_BETWEEN_TICKS and PHASE_BETWEEN_TAKEN (user decision "틱 사이 왕복",
phase 0-6c5p). The two sides here still exchange once per tick; the
engine's sides use all six markers once they run apart.

DDS keeps one writer's samples of one topic in write order, but not the
order across topics: a marker on the TIME topic can arrive before the
inputs sent ahead of it (phase 0-6c3b). So each side publishes through
its lockstep object, which counts the messages per topic (bus.counting,
the same counting the engine's sides use, phase 0-6c5m), and the marker
carries the counts since the last marker (TimeSync.sent). The receiver
takes the marker, then waits until it has that many messages of each
topic it reads; the first `count` messages of a topic are the tick's
(one writer per topic and side). Messages that arrive early stay for the
next marker.

Preconditions: each counted topic has one writer per side (another
writer's messages would be mixed into the count), a side does not read a
topic it publishes itself, and the lockstep objects exist before the
session's first message (a transient-local topic such as atc_v1_events
would hand a late reader the writer's history, uncounted). Keyed state
topics (strips, MOA board, STCA ...) keep the last sample per key and
cannot be counted: read them as state, not through the lockstep. A
one-process engine on the same partition would mix its own markers in.
The engine's mid-tick and between-tick markers carry counts too (phases
0-6c5m, 0-6c5p): a
receiver of them must take every marker of the other side in order,
since _next drops markers of other phases and a skipped marker's count
would be lost.

Across processes this needs a bus that reaches the other process (DdsBus
with a shared partition). In one process the coordinator
(runtime.simulation_engine) still calls both sides directly.

    python -m bus.lockstep core --partition P --ticks N    # demo core side (see bus/test/test_lockstep.py)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterable

from bus import topics, v1
from bus.counting import CountingBus
from bus.dds import QOS_TABLE

INPUT_COMPLETE = v1.TickPhase.PHASE_INPUT_COMPLETE
TICK_DONE = v1.TickPhase.PHASE_TICK_DONE


def wait_for_readers(bus, topic: str, timeout_s: float = 10.0) -> None:
    """Block until another process reads `topic` (DDS discovery) - before the first message of a session."""
    end = time.monotonic() + timeout_s
    while not bus.has_readers(topic):
        if time.monotonic() > end:
            raise TimeoutError(f"no reader of {topic} after {timeout_s} s")
        time.sleep(0.01)


class _Side:
    """One side of the lockstep: publishes with counts per topic, takes the other side's messages by the counts."""

    def __init__(self, bus, sender: str, read_topics: Iterable[str]):
        read_topics = list(read_topics)
        keyed = [topic for topic in read_topics if QOS_TABLE[topic][3]]
        if keyed:
            raise ValueError(f"keyed topics keep one sample per key and cannot be counted: {keyed}")
        self.bus = bus
        self.sender = sender
        self._counting = CountingBus(bus)
        self._time = bus.reader(topics.TIME)
        self._marks: list = []          # the other side's markers, oldest first; [0] is the one being taken
        self._readers = {topic: bus.reader(topic) for topic in read_topics}
        self._received: dict[str, list] = {topic: [] for topic in read_topics}

    def publish(self, topic: str, message) -> None:
        """Publish a message of this tick (counted for the next marker)."""
        self._counting.publish(topic, message)

    def _mark(self, tick: int, time_s: float, phase: v1.TickPhase) -> None:
        sent = self._counting.take_sent()
        self.bus.publish(topics.TIME, v1.TimeSync(
            stamp=v1.Stamp(tick=tick, time_s=time_s), mode=v1.ClockMode.CLOCK_LOCKSTEP,
            speed=1.0, phase=phase, sender=self.sender, sent=sent,
        ))

    def _next(self, phase: v1.TickPhase, end: float) -> tuple[v1.TimeSync, dict[str, list]]:
        """
        The other side's next marker in `phase` and the messages it counts.
        The marker stays first in line until all its messages are here, so
        a call that times out can be repeated.
        """

        while not self._marks:
            self._marks.extend(mark for mark in self._time.take() if mark.phase == phase and mark.sender != self.sender)
            if self._marks:
                break
            if time.monotonic() > end:
                raise TimeoutError(f"no {phase.name} from the other side")
            time.sleep(0.0002)
        mark = self._marks[0]
        counts = {entry.topic: entry.count for entry in mark.sent}
        while True:
            for topic, reader in self._readers.items():
                self._received[topic].extend(reader.take())
            missing = {topic: (len(self._received[topic]), counts[topic]) for topic in self._readers
                       if len(self._received[topic]) < counts.get(topic, 0)}
            if not missing:
                break
            if time.monotonic() > end:
                raise TimeoutError(f"tick {mark.stamp.tick}: messages (got, sent) still missing {missing}")
            time.sleep(0.0002)
        self._marks.pop(0)
        taken = {}
        for topic, messages in self._received.items():
            count = counts.get(topic, 0)
            taken[topic], self._received[topic] = messages[:count], messages[count:]
        return mark, taken


class LockstepSimulator(_Side):
    """Simulator side: closes a tick's inputs and waits for the core to finish the tick."""

    def __init__(self, bus, output_topics: Iterable[str] = (), sender: str = "sim"):
        super().__init__(bus, sender, output_topics)

    def input_complete(self, tick: int, time_s: float) -> None:
        self._mark(tick, time_s, INPUT_COMPLETE)

    def wait_done(self, tick: int, timeout_s: float = 10.0) -> dict[str, list]:
        """
        The core's outputs of `tick` per topic in `output_topics`, once the
        core has finished the tick. Earlier ticks the simulator did not
        wait for are taken and dropped with their outputs.
        """

        end = time.monotonic() + timeout_s
        while True:
            try:
                mark, outputs = self._next(TICK_DONE, end)
            except TimeoutError as error:
                raise TimeoutError(f"core did not finish tick {tick} in {timeout_s} s ({error})") from None
            if mark.stamp.tick == tick:
                return outputs
            if mark.stamp.tick > tick:
                raise RuntimeError(f"core finished tick {mark.stamp.tick} while the simulator waits for {tick}")


class LockstepCore(_Side):
    """Core side: takes a tick's inputs counted by the simulator's PHASE_INPUT_COMPLETE, then reports the tick done."""

    def __init__(self, bus, input_topics: Iterable[str], sender: str = "core"):
        super().__init__(bus, sender, input_topics)

    def next_tick(self, timeout_s: float = 10.0) -> tuple[int, float, dict[str, list]]:
        """(tick, time, inputs per topic) of the next tick the simulator closed."""
        end = time.monotonic() + timeout_s
        try:
            mark, inputs = self._next(INPUT_COMPLETE, end)
        except TimeoutError as error:
            raise TimeoutError(f"no tick closed in {timeout_s} s ({error})") from None
        return mark.stamp.tick, mark.stamp.time_s, inputs

    def done(self, tick: int, time_s: float) -> None:
        self._mark(tick, time_s, TICK_DONE)


def _demo_core(partition: str, ticks: int) -> int:
    """Core side of the two-process test: reports the coordination values it got per tick as an Event."""
    from bus.dds import DdsBus

    bus = DdsBus(partition=partition)
    core = LockstepCore(bus, [topics.COORDINATION])
    wait_for_readers(bus, topics.TIME)
    wait_for_readers(bus, topics.EVENTS)
    for _ in range(ticks):
        tick, time_s, inputs = core.next_tick()
        values = [m.value for m in inputs[topics.COORDINATION]]
        core.publish(topics.EVENTS, v1.Event(
            stamp=v1.Stamp(tick=tick, time_s=time_s), event_id=f"{tick}.1", kind="LOCKSTEP_TICK",
            category=v1.EventCategory.EC_LIFECYCLE, source="core", target="", cause="",
            data_json=json.dumps({"values": values}), order=None,
        ))
        core.done(tick, time_s)
    time.sleep(0.2)     # let the last samples reach the simulator
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("role", choices=["core"])
    parser.add_argument("--partition", required=True)
    parser.add_argument("--ticks", type=int, default=100)
    args = parser.parse_args(argv)
    return _demo_core(args.partition, args.ticks)


if __name__ == "__main__":
    sys.exit(main())
