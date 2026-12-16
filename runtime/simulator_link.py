"""
The core's side of what the simulator reports (phase 0-6c3b2,
docs/architecture/21_phase0_engine_split.md section 16.3, 0-6c3b2).

The simulator sends its events without an id (topics.SIM_EVENTS) and its
coordination messages (topics.COORDINATION), each with its place in the
tick (v1.SimOrder, sim.outbox). The core takes a step's messages at that
step of its own order of the tick (`take`) and, by sequence number,
numbers each event (World.emit: the core numbers every event of the
session) and applies each coordination message
(operations.coordination.CoordinationLink.apply). The ids "<tick>.<n>"
and the order of state changes are those they had while both sides were
one object.

In one process the coordinator (runtime.simulation_engine) calls `take`
right after the simulator's step, and for SS_BETWEEN_TICKS right after
the simulator sent them (session start, the instructor) and again at the
start of a tick's operations steps. A message without an order (not
from the simulator) is taken first, at the next `take` of any step.
A core without the MCRC operations runs no operations steps, so the
simulator sends nothing with SS_BETWEEN_TICKS there.
"""

from __future__ import annotations

from bus import topics, v1
from runtime.event_stream import sim_event_of


class SimulatorLink:
    def __init__(self, world, bus) -> None:
        self.world = world
        self._coordination = bus.reader(topics.COORDINATION)
        self._events = bus.reader(topics.SIM_EVENTS)
        self._waiting: list = []          # messages of a step not taken yet

    def take(self, step: v1.SimStep) -> None:
        """Number the simulator's events of `step` and apply its coordination messages, in the order sent."""
        self._waiting += self._coordination.take()
        self._waiting += self._events.take()
        now = [message for message in self._waiting if message.order is None or message.order.step == step]
        if not now:
            return
        self._waiting = [message for message in self._waiting if message.order is not None
                         and message.order.step != step]
        now.sort(key=lambda message: (message.order is not None, message.order.seq if message.order else 0))
        operations = self.world.operations
        failure = None
        for message in now:
            # the simulator has already acted on every message of the step, so one the core refuses
            # (apply_coordination's ValueError) does not keep the later ones from it; the first
            # refusal is raised once the step is applied
            try:
                if isinstance(message, v1.Event):
                    self.world.emit(sim_event_of(message))
                elif operations is not None:      # a core without the MCRC operations has nothing to coordinate
                    operations.coordination.apply(self.world, message)
            except ValueError as error:
                failure = failure or error
        if failure is not None:
            raise failure

    def clear(self) -> None:
        """A new session: what the old one's simulator sent is not taken."""
        self._waiting = []
        self._coordination.take()
        self._events.take()

    def close(self) -> None:
        """Stop reading the bus (the engine ended on a bus that outlives it)."""
        self._coordination.close()
        self._events.close()
