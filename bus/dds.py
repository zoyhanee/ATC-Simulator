"""
DDS message bus (phase 0-2 slice F1, ADR-0002, docs/architecture/21_phase0_engine_split.md).

Same API as bus.inproc.InProcessBus - `reader(topic)` / `Reader.take()`,
`publish`, `dispose`, `has_readers`, `clear`, the `published` /
`disposed` counters - on Cyclone DDS, with the topic QoS of
interfaces/README.md ("토픽과 QoS"). The engine runs unchanged on either.

* One participant per bus, one writer per topic. Readers and writers of
  a bus share a partition: a unique one by default, so parallel runs on
  one machine never see each other's messages; processes that work
  together (simulator, core, console) pass the same partition name.
* Readers in the same process get a message as soon as `publish`
  returns (Cyclone's local delivery), so a tick's publish-then-take
  works as with InProcessBus.
* Keyed state topics (strips, MOA board, STCA ...) keep the last sample
  per instance (KEEP_LAST 1): a reader that takes less often than the
  writer publishes sees the latest value only. A disposed instance
  reaches the reader as `Disposed(last sample)`.
* Unkeyed streams are kept whole on the reader side (KEEP_ALL), also
  `atc_v1_events`, whose writer keeps only the last 200 for late joiners.
"""

from __future__ import annotations

import time
import uuid
from collections import Counter
from collections.abc import Iterable

from cyclonedds.core import InstanceState, Policy, Qos
from cyclonedds.domain import DomainParticipant
from cyclonedds.pub import DataWriter, Publisher
from cyclonedds.sub import DataReader, Subscriber
from cyclonedds.topic import Topic
from cyclonedds.util import duration

from bus import topics
from bus.inproc import Disposed

_RELIABLE = Policy.Reliability.Reliable(duration(seconds=1))
_BEST_EFFORT = Policy.Reliability.BestEffort

# topic -> (reliable, transient_local, writer history depth (0 = KEEP_ALL), keyed)
QOS_TABLE: dict[str, tuple[bool, bool, int, bool]] = {
    topics.SESSION: (True, True, 1, True),
    topics.TIME: (True, False, 0, False),
    topics.HEARTBEAT: (False, False, 1, True),
    topics.SENSOR_STATUS: (True, True, 1, True),
    topics.PLOTS: (True, False, 0, False),
    topics.ADSB: (True, False, 0, False),
    topics.DAY_PLAN: (True, True, 1, True),
    topics.FLIGHT_PLAN_FILED: (True, False, 0, False),
    topics.COORDINATION: (True, False, 0, False),
    topics.SYSTEM_TRACKS: (True, True, 1, False),
    topics.FLIGHT_STRIPS: (True, True, 1, True),
    topics.FLIGHT_ENDED: (True, True, 1, True),
    topics.MOA_BOARD: (True, True, 1, True),
    topics.AERODROMES: (True, True, 1, True),
    topics.STCA: (True, True, 1, True),
    topics.EVENTS: (True, True, 200, False),
    topics.SIM_EVENTS: (True, False, 0, False),
    topics.COMMAND_STATE: (True, True, 1, True),
    topics.CONTROL_INPUT: (True, False, 0, False),
    topics.CONTROL_RESULT: (True, False, 0, False),
    topics.CLEARANCE: (True, False, 0, False),
    topics.COMMAND_PROGRESS: (True, False, 0, False),
    topics.CORE_STATE: (True, False, 0, False),
    topics.AI_SETTING: (True, False, 0, False),
    topics.AI_NOTES: (True, False, 0, False),
    topics.SIM_CONTROL: (True, False, 0, False),
    topics.SIM_STATUS: (True, True, 8, True),     # each request's outcome reaches the console (SimLink)
    topics.SIM_SETUP: (True, True, 1, True),
    topics.INSTRUCTOR: (True, True, 1, False),
}


def _qos(topic: str, side: str) -> Qos:
    reliable, transient, depth, keyed = QOS_TABLE[topic]
    durability = Policy.Durability.TransientLocal if transient else Policy.Durability.Volatile
    if side == "reader" and not keyed:
        history = Policy.History.KeepAll
    else:
        history = Policy.History.KeepLast(depth) if depth else Policy.History.KeepAll
    return Qos(_RELIABLE if reliable else _BEST_EFFORT, durability, history)


class DdsReader:
    def __init__(self, topic: str, reader: DataReader, owner: list | None = None):
        self.topic = topic
        self._reader = reader
        self._last: dict[int, object] = {}       # instance handle -> last sample (keyed topics)
        # a topic with no key has one instance, which DDS calls disposed when a writer of it goes
        # (a console that closes): that ends nothing, so only keyed topics give Disposed (0-4d3)
        annotations = getattr(topics.TYPES.get(topic), "__idl_field_annotations__", None) or {}
        self._keyed = any(field.get("key") for field in annotations.values())
        self._owner = owner                      # the bus's reader list of the topic

    def close(self) -> None:
        """Stop reading and delete the DataReader (a session that ended on a bus that outlives it, 0-4d2)."""
        if self._owner is not None and self in self._owner:
            self._owner.remove(self)
        self._owner = None
        if self._reader is not None:
            self._reader.__del__()        # dds_delete (idempotent: the entity is unregistered)
            self._reader = None
        self._last.clear()

    def take(self) -> list:
        """All samples received since the last take (Disposed for ended instances)."""
        out: list = []
        if self._reader is None:
            return out
        while True:
            samples = self._reader.take(N=256)
            if not samples:
                return out
            for sample in samples:
                info = sample.sample_info
                if info.valid_data:
                    out.append(sample)
                    self._last[info.instance_handle] = sample
                if self._keyed and info.instance_state == InstanceState.NotAliveDisposed:
                    last = self._last.pop(info.instance_handle, None)
                    if last is not None:
                        out.append(Disposed(last))

    def matched_writers(self) -> int:
        """The writers DDS matched with this reader (its own participant's included)."""
        return self._reader.get_subscription_matched_status().current_count if self._reader is not None else 0

    def __len__(self) -> int:
        return len(self._reader.read(N=1024)) if self._reader is not None else 0


class DdsBus:
    def __init__(self, partition: str | None = None, domain_id: int = 0):
        self.partition = partition or f"atc-{uuid.uuid4().hex[:12]}"
        self.domain_id = domain_id
        self.participant = DomainParticipant(domain_id)
        scope = Qos(Policy.Partition([self.partition]))
        self._publisher = Publisher(self.participant, qos=scope)
        self._subscriber = Subscriber(self.participant, qos=scope)
        self._topics: dict[str, Topic] = {}
        self._writers: dict[str, DataWriter] = {}
        self._readers: dict[str, list[DdsReader]] = {}
        self.published: Counter = Counter()
        self.disposed: Counter = Counter()
        # topics reported as read with no reader, so writers go on publishing them (topics.RETAINED)
        self.retain: frozenset = frozenset()

    @staticmethod
    def _type_of(topic: str) -> type:
        try:
            return topics.TYPES[topic]
        except KeyError:
            raise KeyError(f"unknown topic {topic!r}") from None

    def _topic(self, topic: str) -> Topic:
        if topic not in self._topics:
            self._topics[topic] = Topic(self.participant, topic, self._type_of(topic), qos=_qos(topic, "writer"))
        return self._topics[topic]

    def _writer(self, topic: str) -> DataWriter:
        if topic not in self._writers:
            self._writers[topic] = DataWriter(self._publisher, self._topic(topic), qos=_qos(topic, "writer"))
        return self._writers[topic]

    def open_writers(self, names: Iterable[str]) -> None:
        """
        Make the writers of `names` now: a process that works with another (python -m corehost, 0-6c6e) does so
        before its first publish, so that DDS discovery has found the other side's readers by then.
        """
        for topic in names:
            self._writer(topic)

    def remote_readers(self, topic: str) -> int:
        """How many readers of other participants this bus's writer of `topic` has found (DDS discovery)."""
        matched = self._writer(topic).get_publication_matched_status().current_count
        return max(0, matched - len(self._readers.get(topic, ())))

    def wait_for_readers(self, names: Iterable[str], timeout_s: float, poll_s: float = 0.02) -> None:
        """
        Wait until this bus's writer of each topic of `names` has found a reader of another participant (a
        process that works with this one is up and reads them; a reliable volatile message written before
        that is lost to it). TimeoutError names the topics still unread.
        """
        names = sorted(names)
        end = time.monotonic() + timeout_s
        while True:
            unread = [topic for topic in names if self.remote_readers(topic) == 0]
            if not unread:
                return
            if time.monotonic() > end:
                raise TimeoutError(f"no reader of {unread} found after {timeout_s} s (partition {self.partition})")
            time.sleep(poll_s)

    def reader(self, topic: str) -> DdsReader:
        readers = self._readers.setdefault(topic, [])
        reader = DdsReader(topic, DataReader(self._subscriber, self._topic(topic), qos=_qos(topic, "reader")), readers)
        readers.append(reader)
        return reader

    def _check(self, topic: str, message) -> None:
        expected = self._type_of(topic)
        if not isinstance(message, expected):
            raise TypeError(f"{topic} carries {expected.__name__}, not {type(message).__name__}")

    def has_readers(self, topic: str) -> bool:
        if topic in self.retain or self._readers.get(topic):
            return True
        return self._writer(topic).get_publication_matched_status().current_count > 0

    def publish(self, topic: str, message) -> None:
        self._check(topic, message)
        self.published[topic] += 1
        self._writer(topic).write(message)

    def dispose(self, topic: str, message) -> None:
        """End the keyed instance of `message` (readers get a Disposed)."""
        self._check(topic, message)
        self.disposed[topic] += 1
        self._writer(topic).dispose(message)

    def clear(self) -> None:
        """Drop undelivered messages of this bus's readers (session reset), not the simulator control channel's."""
        for topic, readers in self._readers.items():
            if topic in topics.SIM_CHANNEL:
                continue
            for reader in readers:
                reader.take()

    def close(self) -> None:
        """Delete the participant and everything under it."""
        self._readers.clear()
        self._writers.clear()
        self._topics.clear()
        self.participant = None
