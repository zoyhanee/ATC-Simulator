"""
The simulator's side of the markers (phase 0-6c5v,
docs/architecture/21_phase0_engine_split.md): what it reads of the core
comes through a gate that hands out only what the core's markers
counted, as a simulator whose core runs in a process of its own must.

The core answers each of the simulator's markers with one of its own
(PHASE_BETWEEN_TICKS -> PHASE_BETWEEN_TAKEN, PHASE_INPUT_COMPLETE ->
PHASE_COMMANDS_DONE, PHASE_FLIGHT_DONE -> PHASE_TICK_DONE), stamped
with the same tick. The simulator takes the core's markers (topics.TIME,
sender "core") in order and admits the messages each counts through its
gate (bus.gate over `topics.FROM_CORE`: clearances, the core's state,
its numbered events, its agents' notes) before it reads them. The
symmetric half of runtime.core_side, which admits the simulator's
messages on the simulator's markers.

`wait` admits up to the answer to the simulator's last marker: an
earlier answer that came late (a core step that raised after its marker
went) is admitted first, so the two sides' markers stay paired. A marker
whose messages do not all come (the gate's timeout) stays and is
admitted first the next time; a session's end drops it (`drop`).

The simulator's reader of the core's events is made at each session's
start, after the marker before it; a transient-local topic (EVENTS on
DDS) hands such a late reader the writer's earlier history, uncounted
(bus/lockstep.py preconditions), which the gate would release as the
next marker's. The simulator drops what came by then; a simulator in a
process of its own is to keep one reader for its life. In one process
the coordinator waits for the core's answer right after it pumped the
core (SimulationEngine with split_core).
"""

from __future__ import annotations

import time
from typing import Any

from bus import topics, v1
from bus.gate import GatedBus

# the core's answer to each of the simulator's markers
ANSWERS = {
    v1.TickPhase.PHASE_BETWEEN_TICKS: v1.TickPhase.PHASE_BETWEEN_TAKEN,
    v1.TickPhase.PHASE_INPUT_COMPLETE: v1.TickPhase.PHASE_COMMANDS_DONE,
    v1.TickPhase.PHASE_FLIGHT_DONE: v1.TickPhase.PHASE_TICK_DONE,
}


class SimSide:
    """The simulator's reading of the core's markers on the bus, admitting what each counts."""

    def __init__(self, gate: GatedBus, shared_bus: Any) -> None:
        self.gate = gate
        # the core's markers, read on the bus (the simulator's participant on DDS; they are not counted)
        self._time = shared_bus.reader(topics.TIME)
        self._pending: list = []     # markers taken and not admitted yet (messages that did not come)
        self.last = None             # the last marker admitted

    def wait(self, phase: v1.TickPhase, tick: int, timeout_s: float = 10.0) -> None:
        """
        Admit the core's markers in order up to its answer to the simulator's marker of `phase` at
        `tick`, waiting for it (a bus that delivers later, DDS) until the timeout passed.
        """
        answer = ANSWERS[phase]
        deadline = time.monotonic() + timeout_s
        while True:
            for mark in self._admit(timeout_s):
                if mark.phase == answer and mark.stamp.tick == tick:
                    return
            if time.monotonic() >= deadline:
                raise TimeoutError(f"the core's answer to {phase.name} at tick {tick} did not come in {timeout_s} s")
            time.sleep(0.001)

    def admit_arrived(self) -> None:
        """
        Admit the core's markers that came, waiting for none (after a core step that raised, so that
        its error is the one raised). A marker whose messages have not all come stays for the next time.
        """
        try:
            self._admit(0.0)
        except TimeoutError:
            pass

    def _admit(self, timeout_s: float) -> list:
        admitted = []
        self._pending.extend(mark for mark in self._time.take() if mark.sender == "core")
        while self._pending:
            self.gate.admit(self._pending[0].sent, timeout_s)
            self.last = self._pending.pop(0)
            admitted.append(self.last)
        return admitted

    def drop(self) -> None:
        """
        Drop the markers taken and not admitted (a session's end, with the gate's drop_held; also before the
        session's start with a core in another process, 0-6c6e).
        """
        self._time.take()
        self._pending.clear()

    def close(self) -> None:
        self._time.close()
        self._pending.clear()
