"""
In-process message bus (phase 0-2, docs/architecture/21_phase0_engine_split.md).

Same process, deterministic: a reader gets the messages of its topic in
publish order. Like a VOLATILE DDS reader it only gets what is published
after it was created, except on the session-scoped topics of
`topics.LATCHED` (session, radar sites), where a new reader first gets
the last sample of each instance, as a TRANSIENT_LOCAL DDS reader does.

Every published message is serialised and deserialised (CDR) for every
reader, so a consumer can only use what the message contract carries
and readers never share objects. DdsBus (Cyclone DDS, process split)
will offer the same publish / reader API.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass

from bus import topics


@dataclass(frozen=True, slots=True)
class Disposed:
    """
    A keyed instance ended (DDS NOT_ALIVE_DISPOSED), e.g. an STCA alert
    that is no longer raised. `message` is the last sample of the
    instance (it carries the key). Readers of keyed topics get these in
    order with the messages.
    """

    message: object


class Reader:
    def __init__(self, topic: str, owner: list | None = None):
        self.topic = topic
        self._queue: deque = deque()
        self._owner = owner          # the bus's reader list of the topic

    def close(self) -> None:
        """Stop reading (a reader of a session that ended on a bus that outlives it, phase 0-4d2)."""
        if self._owner is not None and self in self._owner:
            self._owner.remove(self)
        self._owner = None
        self._queue.clear()

    def take(self) -> list:
        """All messages received since the last take, oldest first."""
        out = list(self._queue)
        self._queue.clear()
        return out

    def __len__(self) -> int:
        return len(self._queue)


class InProcessBus:
    def __init__(self, roundtrip: bool = True):
        self.roundtrip = roundtrip
        self._readers: dict[str, list[Reader]] = {}
        self._latched: dict[str, dict] = {topic: {} for topic in topics.LATCHED}
        self.published: Counter = Counter()
        self.disposed: Counter = Counter()

    @staticmethod
    def _type_of(topic: str) -> type:
        try:
            return topics.TYPES[topic]
        except KeyError:
            raise KeyError(f"unknown topic {topic!r}") from None

    def reader(self, topic: str) -> Reader:
        self._type_of(topic)
        readers = self._readers.setdefault(topic, [])
        reader = Reader(topic, readers)
        readers.append(reader)
        for message in self._latched.get(topic, {}).values():
            reader._queue.append(self._copy(message))
        return reader

    def _copy(self, message):
        return type(message).deserialize(message.serialize()) if self.roundtrip else message

    def has_readers(self, topic: str) -> bool:
        """Whether anyone reads `topic` (lets a writer skip building messages nobody gets)."""
        return bool(self._readers.get(topic))

    def publish(self, topic: str, message) -> None:
        expected = self._type_of(topic)
        if not isinstance(message, expected):
            raise TypeError(f"{topic} carries {expected.__name__}, not {type(message).__name__}")
        self.published[topic] += 1
        latched = self._latched.get(topic)
        if latched is not None:
            latched[topics.LATCHED[topic](message)] = self._copy(message)
        readers = self._readers.get(topic, ())
        if not readers:
            return
        data = message.serialize() if self.roundtrip else None
        for reader in readers:
            reader._queue.append(expected.deserialize(data) if self.roundtrip else message)

    def dispose(self, topic: str, message) -> None:
        """End the keyed instance of `message` (readers get a Disposed)."""
        expected = self._type_of(topic)
        if not isinstance(message, expected):
            raise TypeError(f"{topic} carries {expected.__name__}, not {type(message).__name__}")
        self.disposed[topic] += 1
        latched = self._latched.get(topic)
        if latched is not None:
            latched.pop(topics.LATCHED[topic](message), None)
        readers = self._readers.get(topic, ())
        if not readers:
            return
        data = message.serialize() if self.roundtrip else None
        for reader in readers:
            reader._queue.append(Disposed(expected.deserialize(data) if self.roundtrip else message))

    def clear(self) -> None:
        """Drop undelivered messages (session reset), not those of the simulator control channel."""
        for topic, readers in self._readers.items():
            if topic in topics.SIM_CHANNEL:
                continue
            for reader in readers:
                reader._queue.clear()
