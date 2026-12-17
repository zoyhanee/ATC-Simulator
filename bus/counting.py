"""
One side's view of a shared bus that counts what the side publishes
(phase 0-6c5m; bus/lockstep.py "lockstep", interfaces/README.md).

A lockstep marker (TimeSync) carries the number of messages per topic
its side published since its last marker, so the receiver can wait for
all of them (DDS orders one writer's samples of a topic, not samples
across topics). The parts of a side (the core's control boundary, STCA,
flight data, the simulator's outbox, radar plots ...) publish on the bus
directly; giving each side a CountingBus over the shared bus counts all
of them without the parts knowing. Everything else (readers, dispose,
clear ...) goes to the bus under it unchanged.

Only topics without a key are counted: a keyed topic keeps the last
sample per key, so a receiver could never get all of them
(`topics.KEYED`, bus/lockstep.py preconditions). The exceptions are the
announced keyed topics (`topics.ANNOUNCED`, the session, phase 0-6c5w):
their count tells the receiver to wait for a new sample, not for that
many. Disposes end keyed instances and are not counted either, nor are
the markers themselves (atc_v1_time).
"""

from __future__ import annotations

from collections import Counter

from bus import topics, v1


class CountingBus:
    """A side's publishes on `bus`, counted per unkeyed or announced topic until the side's next marker takes them."""

    def __init__(self, bus) -> None:
        self.bus = bus
        self._sent: Counter[str] = Counter()

    def publish(self, topic: str, message) -> None:
        self.bus.publish(topic, message)
        if topic != topics.TIME and (topic not in topics.KEYED or topic in topics.ANNOUNCED):
            self._sent[topic] += 1

    def pending(self) -> dict[str, int]:
        """Messages per topic published since the last take_sent (a copy; nothing is taken)."""
        return dict(self._sent)

    def take_sent(self) -> list[v1.TopicCount]:
        """The counts for the side's next marker, by topic name; counting starts again from zero."""
        sent = [v1.TopicCount(topic=topic, count=count) for topic, count in sorted(self._sent.items())]
        self._sent.clear()
        return sent

    def __getattr__(self, name: str):
        # reader, has_readers, dispose, clear, close ... of the bus under it (reads only: an attribute
        # set on this view stays on it). Before `bus` is set (a copy being built) nothing is delegated.
        bus = self.__dict__.get("bus")
        if bus is None:
            raise AttributeError(name)
        return getattr(bus, name)
