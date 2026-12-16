"""
What the simulator reports to the core: its events and its coordination
messages, each with its place in the tick (phase 0-6c3b2; the flight plans
it files, phase 0-6c3c3b,
docs/architecture/21_phase0_engine_split.md section 16.3, 0-6c3b2).

The core numbers every event of a session, the simulator's too (decided
2026-12-16). So the simulator sends an event without an id
(topics.SIM_EVENTS) and every message it sends the core - an event, a
Coordination or the progress of a clearance (CommandProgress, phase
0-6c3c1) - carries a `v1.SimOrder`: the step of the tick that sent
it and a sequence number over all three topics. The core takes a step's
messages at that step of its own order and applies them by sequence
number (runtime.simulator_link), so the ids "<tick>.<n>" are the ones
they had while both sides were one object.

A message sent outside a tick's steps (the MOA occupants placed at the
start of a session, the instructor's runway and wind) has the step
SS_BETWEEN_TICKS.

In a session the outbox keeps the events it sent (`sent`, by sequence
number) until the core's Event message of each comes back on EVENTS with
the same order and the id the core gave it (phase 0-6c5h,
sim.engine.SimulatorEngine.take_core_events). The sequence starts again
at 1 with each outbox, so a message matches a kept event only with the
same step and kind as well.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from bus import topics, v1
from runtime.event_stream import event_message
from runtime.sim_event import SimEvent

PROGRESS = {"EXECUTING": v1.CommandStatus.CS_EXECUTING, "COMPLETED": v1.CommandStatus.CS_COMPLETED,
            "CANCELLED": v1.CommandStatus.CS_CANCELLED}


class SimOutbox:
    def __init__(self, bus) -> None:
        self.bus = bus
        self._step = v1.SimStep.SS_BETWEEN_TICKS
        self._seq = 0
        # the events sent and not numbered yet with their step, by sequence number, while the simulator
        # reads their ids back from the core's Event messages (SimulatorEngine in a session, phase
        # 0-6c5h); None: not kept
        self.sent: dict[int, tuple[v1.SimStep, SimEvent]] | None = None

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
        order = self._order()
        if self.sent is not None:
            self.sent[order.seq] = (order.step, event)
        self.bus.publish(topics.SIM_EVENTS, event_message(event, order=order))

    def coordinate(self, message: v1.Coordination) -> None:
        """A coordination message (its `order` is set here)."""
        message.order = self._order()
        self.bus.publish(topics.COORDINATION, message)

    def file_plan(self, plan: v1.PlannedFlight) -> None:
        """A flight plan filed with the core during the session (its `order` is set here)."""
        plan.order = self._order()
        self.bus.publish(topics.FLIGHT_PLAN_FILED, plan)

    def progress(self, command_id: str, status: str, tick: int, time: float) -> None:
        """How an aircraft follows a clearance: EXECUTING / COMPLETED / CANCELLED (runtime.state_events)."""
        self.bus.publish(topics.COMMAND_PROGRESS, v1.CommandProgress(
            stamp=v1.Stamp(tick=tick, time_s=time), command_id=command_id, status=PROGRESS[status],
            order=self._order()))
