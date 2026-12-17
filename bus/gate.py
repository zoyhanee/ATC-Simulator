"""
The receiving side's view of a shared bus that hands out only the
messages the other side's lockstep markers counted (phase 0-6c5s;
bus/lockstep.py "lockstep", bus/counting.py).

A side's parts (the core's simulator link, its tracker, its ADS-B
receiver ...) each read the bus with readers of their own. Across
processes DDS can deliver a topic's messages before or after the marker
that counts them (it keeps one writer's order within a topic, not across
topics). Giving the side a GatedBus over the shared bus holds every
reader of a gated topic to what the markers admitted so far, without the
parts knowing: the side takes the other side's marker and calls `admit`
with its counts, which waits until each gated reader has that many
messages more, then releases them. Messages that come early stay held
for the next marker.

Gated are the other side's counted topics that this side reads
(`topics.FROM_SIMULATOR` for the core, `topics.FROM_CORE` for the
simulator, phase 0-6c5v). Everything else (other topics' readers,
publish, dispose, has_readers ...) goes to the shared bus unchanged.
One writer per gated topic (bus/lockstep.py preconditions): a message
of anyone else would be held as if it were the other side's.
A gated reader must exist before the other side publishes what its next
marker counts (create readers right after a marker), or that admit waits
for messages the reader never gets.
"""

from __future__ import annotations

import time
from collections.abc import Iterable

from bus import topics, v1


class GatedReader:
    """A reader of a gated topic: its take gives only the messages admitted so far, oldest first."""

    def __init__(self, reader, owner: list) -> None:
        self._reader = reader
        self._owner = owner         # the gate's readers of the topic (a closed reader leaves it)
        self._held: list = []       # taken from the shared bus, oldest first
        self._admitted = 0          # how many of `_held` the markers released

    def _pull(self) -> int:
        """Take what the shared bus delivered; the number held."""
        self._held.extend(self._reader.take())
        return len(self._held)

    def take(self) -> list:
        """The messages admitted since the last take."""
        out, self._held = self._held[:self._admitted], self._held[self._admitted:]
        self._admitted = 0
        return out

    def clear(self) -> None:
        """Drop what is held and admitted (the session's end, as the shared bus's clear)."""
        self._reader.take()
        self._held.clear()
        self._admitted = 0

    def close(self) -> None:
        """Stop reading: the gate no longer waits for this reader."""
        if self in self._owner:
            self._owner.remove(self)
        self._reader.close()
        self._held.clear()
        self._admitted = 0

    def __len__(self) -> int:
        return self._admitted


class GatedBus:
    """A side's view of `bus` whose readers of the `gated` topics get only what the other side's markers counted."""

    def __init__(self, bus, gated: Iterable[str]) -> None:
        self.bus = bus
        self.gated = frozenset(gated)
        keyed = self.gated & topics.KEYED
        if keyed or topics.TIME in self.gated:
            raise ValueError(f"only counted topics can be gated, not {sorted(keyed | (self.gated & {topics.TIME}))}")
        self._readers: dict[str, list[GatedReader]] = {}

    def reader(self, topic: str):
        reader = self.bus.reader(topic)
        if topic not in self.gated:
            return reader
        owner = self._readers.setdefault(topic, [])
        gated = GatedReader(reader, owner)
        owner.append(gated)
        return gated

    def admit(self, sent: Iterable[v1.TopicCount], timeout_s: float = 10.0) -> None:
        """
        Release the messages one marker of the other side counted (TimeSync.sent): once every
        reader of each gated topic holds that many messages more than it has released, each
        releases them. Counts of topics this side does not read (or does not gate) are passed by.
        """
        counts = {entry.topic: entry.count for entry in sent if entry.topic in self.gated}
        end = time.monotonic() + timeout_s
        while True:
            missing = {}
            for topic, count in counts.items():
                for reader in self._readers.get(topic, ()):
                    want = reader._admitted + count
                    have = reader._pull()
                    if have < want:
                        missing[topic] = (have - reader._admitted, count)
            if not missing:
                break
            if time.monotonic() > end:
                raise TimeoutError(f"messages (got, sent) still missing after {timeout_s} s: {missing}")
            time.sleep(0.0002)
        for topic, count in counts.items():
            for reader in self._readers.get(topic, ()):
                reader._admitted += count

    def drop_held(self) -> None:
        """
        Drop what the gated readers hold (a session's end, after the shared bus's clear drops what
        was not delivered; the gate leaves the shared bus's own clear to whoever calls it).
        """
        for readers in self._readers.values():
            for reader in readers:
                reader.clear()

    def __getattr__(self, name: str):
        # publish, dispose, has_readers, close ... of the shared bus (as bus.counting.CountingBus)
        bus = self.__dict__.get("bus")
        if bus is None:
            raise AttributeError(name)
        return getattr(bus, name)
