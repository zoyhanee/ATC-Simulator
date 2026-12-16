"""
What the simulator reports to the core: its events and its coordination
messages, each with its place in the tick (phase 0-6c3b2,
docs/architecture/21_phase0_engine_split.md section 16.3, 0-6c3b2).

The core numbers every event of a session, the simulator's too (decided
2026-12-16). So the simulator sends an event without an id
(topics.SIM_EVENTS) and every message it sends the core - an event or a
Coordination - carries a `v1.SimOrder`: the step of the tick that sent
it and a sequence number over both topics. The core takes a step's
messages at that step of its own order and applies them by sequence
number (runtime.simulator_link), so the ids "<tick>.<n>" are the ones
they had while both sides were one object.

A message sent outside a tick's steps (the MOA occupants placed at the
start of a session, the instructor's runway and wind) has the step
SS_BETWEEN_TICKS.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from bus import topics, v1
from runtime.event_stream import event_message
from runtime.sim_event import SimEvent


class SimOutbox:
    def __init__(self, bus) -> None:
        self.bus = bus
        self._step = v1.SimStep.SS_BETWEEN_TICKS
        self._seq = 0

    @contextmanager
    def step(self, step: v1.SimStep) -> Iterator[None]:
        """The messages sent inside are those of the tick's `step`."""
        outer, self._step = self._step, step
        try:
            yield
        finally:
            self._step = outer

    def _order(self) -> v1.SimOrder:
        self._seq += 1
        return v1.SimOrder(step=self._step, seq=self._seq)

    def emit(self, event: SimEvent) -> None:
        """An event of the simulator, for the core to number."""
        self.bus.publish(topics.SIM_EVENTS, event_message(event, order=self._order()))

    def coordinate(self, message: v1.Coordination) -> None:
        """A coordination message (its `order` is set here)."""
        message.order = self._order()
        self.bus.publish(topics.COORDINATION, message)
