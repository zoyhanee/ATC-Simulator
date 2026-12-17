"""
The core's side of what the simulator reports (phase 0-6c3b2,
docs/architecture/21_phase0_engine_split.md section 16.3, 0-6c3b2).

The simulator sends its events without an id (topics.SIM_EVENTS), its
coordination messages (topics.COORDINATION) and the progress of the
clearances it flies (topics.COMMAND_PROGRESS, phase 0-6c3c1) and the
flight plans it files (topics.FLIGHT_PLAN_FILED, phase 0-6c3c3b), each
with its place in the tick (v1.SimOrder, sim.outbox). The core takes a
step's messages at that step of its own order of the tick (`take`) and,
by sequence number, numbers each event (World.emit: the core numbers
every event of the session), applies each coordination message
(operations.coordination.CoordinationLink.apply), records each progress
(`progress`, CoreEngine.apply_command_progress) and files each plan
(operations.flight_plans). The ids "<tick>.<n>"
and the order of state changes are those they had while both sides were
one object.

In one process the core (runtime.core_engine.CoreEngine) calls `take`
for each operations step at its place among its own steps, after the
simulator ran them all (CoreEngine.run_operations, phase 0-6c5i), for
the motion and separation steps after the simulator flew the tick
(CoreEngine.take_flight, phase 0-6c5j), and for SS_BETWEEN_TICKS right after
the simulator sent them (session start, the instructor: the round trip
between ticks, phase 0-6c5p) and again at the start of a tick's operations
steps (CoreEngine.take_between_ticks: the
core answers with its state only when it took something, phase 0-6c5d;
`taken` counts the messages taken). A message without an order (not
from the simulator) is taken first, at the next `take` of any step.
A core without the MCRC operations runs no operations steps, so the
simulator sends nothing with SS_BETWEEN_TICKS there.
"""

from __future__ import annotations

from bus import topics, v1
from runtime.event_stream import sim_event_of

STATUS = {v1.CommandStatus.CS_EXECUTING: "EXECUTING", v1.CommandStatus.CS_COMPLETED: "COMPLETED",
          v1.CommandStatus.CS_CANCELLED: "CANCELLED"}


class SimulatorLink:
    def __init__(self, world, bus, progress) -> None:
        self.world = world
        self.progress = progress              # CoreEngine.apply_command_progress
        self._coordination = bus.reader(topics.COORDINATION)
        self._events = bus.reader(topics.SIM_EVENTS)
        self._progress = bus.reader(topics.COMMAND_PROGRESS)
        self._plans = bus.reader(topics.FLIGHT_PLAN_FILED)
        self._waiting: list = []          # messages of a step not taken yet
        self.taken = 0                    # messages taken in the session (counted before they are applied)

    def take(self, step: v1.SimStep) -> None:
        """Number the simulator's events of `step`, apply its coordination and progress, file its plans, in order."""
        self._waiting += self._coordination.take()
        self._waiting += self._events.take()
        self._waiting += self._progress.take()
        self._waiting += self._plans.take()
        now = [message for message in self._waiting if message.order is None or message.order.step == step]
        if not now:
            return
        self._waiting = [message for message in self._waiting if message.order is not None
                         and message.order.step != step]
        now.sort(key=lambda message: (message.order is not None, message.order.seq if message.order else 0))
        self.taken += len(now)
        operations = self.world.operations
        failure = None
        for message in now:
            # the simulator has already acted on every message of the step, so one the core refuses
            # (apply_coordination's ValueError) does not keep the later ones from it; the first
            # refusal is raised once the step is applied
            try:
                if isinstance(message, v1.Event):
                    self.world.emit(sim_event_of(message))
                elif isinstance(message, v1.CommandProgress):
                    self.progress([(message.command_id, STATUS[message.status], message.stamp.tick)])
                elif isinstance(message, v1.PlannedFlight):
                    if operations is not None:
                        operations.flight_plans.file(message)
                elif operations is not None:      # a core without the MCRC operations has nothing to coordinate
                    operations.coordination.apply(self.world, message)
            except ValueError as error:
                failure = failure or error
        if failure is not None:
            raise failure

    def clear(self) -> None:
        """A new session: what the old one's simulator sent is not taken."""
        self._waiting = []
        self.taken = 0
        self._coordination.take()
        self._events.take()
        self._progress.take()
        self._plans.take()

    def close(self) -> None:
        """Stop reading the bus (the engine ended on a bus that outlives it)."""
        self._coordination.close()
        self._events.close()
        self._progress.close()
        self._plans.close()
