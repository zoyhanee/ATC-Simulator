"""
Builds the operational core as a process of its own would (phase 0-6c5u,
docs/architecture/21_phase0_engine_split.md): from a bus and the rebuild of
a session's plan, nothing of the coordinator. Its world, clock, its view of
the bus (bus.counting, behind the gate of bus.gate), its event stream, its
half of a tick (runtime.core_tick) and the side that answers the
simulator's markers (runtime.core_side).

The one-process engine with split_core builds its core here too, with a
clock of its own (set from the simulator's markers and the session), the world it keeps
for the core and its route lookup; besides those only what stays in one
process is passed in (the simulated world for an STCA TRUTH comparison,
bridge T16). The markers carry a tick and a time, not the tick's length:
the clock's tick_rate is the session's, which the core side sets from the
SessionInfo when it opens the session (phase 0-6c6c). Like the core engine,
this module imports nothing of the simulator, the scenarios, physics,
navigation or scoring: whoever starts the core passes the rebuild in
(scenario.session_rebuild.session_plan).

A core in a process of its own (python -m corehost, phase 0-6c6e, `separate`) is
found by its simulator over DDS: its gate reads the simulator's topics from
its making (bus.gate, early), its writers of what the simulator reads are
made at once, and it opens each session only once DDS found the simulator's
readers of them (a message written before is lost to them; a reader of any
other participant counts, a second simulator on the partition is not told
apart). It writes its part of a recorded session's log itself
(`recorder_for`, recording.parts.core_part_recorder, phase 0-6c6f).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from bus import topics, v1
from bus.counting import CountingBus
from bus.gate import GatedBus
from runtime.clock import SimulationClock
from runtime.core_engine import CoreEngine
from runtime.core_side import CoreSide
from runtime.core_tick import CoreTick
from runtime.event_stream import EventStream
from runtime.world import World


class CoreProcess:
    """The core of the sessions the simulator announces on `bus`."""

    # what the core writes for its simulator (its markers and the counted topics it sends)
    WRITES = topics.FROM_CORE | {topics.TIME}

    def __init__(self, bus: Any, rebuild: Callable[[v1.SessionInfo], Any], *, world: World | None = None,
                 clock: SimulationClock | None = None, route_lookup: Any = None, truth: World | None = None,
                 separate: bool = False, wait_s: float = 60.0,
                 recorder_for: Callable[[v1.SessionInfo], Any] | None = None) -> None:
        self.world = world if world is not None else World()
        self.clock = clock if clock is not None else SimulationClock()
        # the simulator's messages only as its markers count them (phase 0-6c5s), what the core sends counted
        # for its own markers (0-6c5m)
        self.gate = GatedBus(bus, topics.FROM_SIMULATOR, early=separate)
        self.bus = CountingBus(self.gate)
        before_open = None
        if separate:
            bus.open_writers(self.WRITES)

            def before_open() -> None:
                bus.wait_for_readers(self.WRITES, wait_s)
        self.core = CoreEngine(self.world, self.clock, self.bus, route_lookup=route_lookup, truth=truth)
        self.events = EventStream(self.bus)
        self.core_tick = CoreTick(self.core, self.bus, self.events)
        # a core in a process of its own records its part of a recorded session (0-6c6f): recorder_for makes the
        # part's recorder (recording.parts.core_part_recorder)
        self.side = CoreSide(self.core_tick, self.gate, rebuild, bus, before_open=before_open,
                             recorder_for=recorder_for)

    def run(self, stop: Callable[[], bool], idle_s: float = 0.001) -> None:
        """
        Answer the simulator's markers until `stop()`. A step that raises ends the loop with its error; the caller
        closes the core. (python -m corehost has a loop of its own that reports the error and goes on.)
        """
        while not stop():
            if not self.side.pump():
                time.sleep(idle_s)

    def close(self) -> None:
        """
        The core withdraws what it published of its session (its strips, MOA states, runways and ended
        flights, 0-6c6d) and stops reading: its session's readers, its radar picture, its own.
        """
        self.side.withdraw()
        self.side.close()
        self.core_tick.close()
        self.core.close()
        self.gate.close_sources()
