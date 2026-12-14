"""
Lockstep time protocol between the simulator and the core
(phase 0-2 slice F1; interfaces/README.md "lockstep").

    simulator                                core
    ---------                                ----
    inputs of tick N (plots, coordination, ...)
    TimeSync(N, PHASE_INPUT_COMPLETE) ─────▶ take the inputs of tick N,
                                              process tick N,
                                     ◀───── TimeSync(N, PHASE_TICK_DONE)
    tick N+1 ...

Readers of a topic get one writer's samples in write order, so every
input of tick N is taken before its PHASE_INPUT_COMPLETE. Across
processes this needs a bus that reaches the other process (DdsBus with a
shared partition). In one process the coordinator
(runtime.simulation_engine) still calls both sides directly.

    python -m bus.lockstep core --partition P --ticks N    # demo core side (see bus/test/test_lockstep.py)
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from bus import topics, v1

INPUT_COMPLETE = v1.TickPhase.PHASE_INPUT_COMPLETE
TICK_DONE = v1.TickPhase.PHASE_TICK_DONE


def wait_for_readers(bus, topic: str, timeout_s: float = 10.0) -> None:
    """Block until another process reads `topic` (DDS discovery) - before the first message of a session."""
    end = time.monotonic() + timeout_s
    while not bus.has_readers(topic):
        if time.monotonic() > end:
            raise TimeoutError(f"no reader of {topic} after {timeout_s} s")
        time.sleep(0.01)


def _mark(bus, tick: int, time_s: float, phase, sender: str) -> None:
    bus.publish(topics.TIME, v1.TimeSync(
        stamp=v1.Stamp(tick=tick, time_s=time_s), mode=v1.ClockMode.CLOCK_LOCKSTEP,
        speed=1.0, phase=phase, sender=sender,
    ))


class LockstepSimulator:
    """Simulator side: closes a tick's inputs and waits for the core to finish the tick."""

    def __init__(self, bus, sender: str = "sim"):
        self.bus = bus
        self.sender = sender
        self._time = bus.reader(topics.TIME)

    def input_complete(self, tick: int, time_s: float) -> None:
        _mark(self.bus, tick, time_s, INPUT_COMPLETE, self.sender)

    def wait_done(self, tick: int, timeout_s: float = 10.0) -> None:
        end = time.monotonic() + timeout_s
        while True:
            for mark in self._time.take():
                if mark.phase == TICK_DONE and mark.stamp.tick == tick:
                    return
            if time.monotonic() > end:
                raise TimeoutError(f"core did not finish tick {tick} in {timeout_s} s")
            time.sleep(0.0002)


class LockstepCore:
    """Core side: takes a tick's inputs up to the simulator's PHASE_INPUT_COMPLETE, then reports the tick done."""

    def __init__(self, bus, input_topics: list[str], sender: str = "core"):
        self.bus = bus
        self.sender = sender
        self._time = bus.reader(topics.TIME)
        self._inputs = {topic: bus.reader(topic) for topic in input_topics}
        self._pending: list = []
        # inputs already taken that belong to a later tick (stamped messages)
        self._early: dict[str, list] = {topic: [] for topic in input_topics}

    def next_tick(self, timeout_s: float = 10.0) -> tuple[int, float, dict[str, list]]:
        """(tick, time, inputs per topic) of the next tick the simulator closed."""
        end = time.monotonic() + timeout_s
        while True:
            # inputs first: everything published before the marker is already here
            marks = self._time.take()
            self._pending.extend(m for m in marks if m.phase == INPUT_COMPLETE)
            if self._pending:
                mark = self._pending.pop(0)
                return mark.stamp.tick, mark.stamp.time_s, self._inputs_of(mark.stamp.tick)
            if time.monotonic() > end:
                raise TimeoutError(f"no tick closed in {timeout_s} s")
            time.sleep(0.0002)

    def _inputs_of(self, tick: int) -> dict[str, list]:
        """
        The inputs of `tick`. With the protocol (the simulator waits for
        PHASE_TICK_DONE) only that tick's inputs are here; if the
        simulator ran ahead, stamped inputs of later ticks are kept for
        their own tick instead of being handed out early.
        """

        inputs = {}
        for topic, reader in self._inputs.items():
            now, later = [], []
            for message in self._early[topic] + reader.take():
                stamp = getattr(message, "stamp", None)
                (later if stamp is not None and stamp.tick > tick else now).append(message)
            self._early[topic] = later
            inputs[topic] = now
        return inputs

    def done(self, tick: int, time_s: float) -> None:
        _mark(self.bus, tick, time_s, TICK_DONE, self.sender)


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
        bus.publish(topics.EVENTS, v1.Event(
            stamp=v1.Stamp(tick=tick, time_s=time_s), event_id=f"{tick}.1", kind="LOCKSTEP_TICK",
            category=v1.EventCategory.EC_LIFECYCLE, source="core", target="", cause="",
            data_json=json.dumps({"values": values}),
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
