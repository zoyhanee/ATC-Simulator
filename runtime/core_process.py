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

    def __init__(self, bus: Any, rebuild: Callable[[v1.SessionInfo], Any], *, world: World | None = None,
                 clock: SimulationClock | None = None, route_lookup: Any = None, truth: World | None = None) -> None:
        self.world = world if world is not None else World()
        self.clock = clock if clock is not None else SimulationClock()
        # the simulator's messages only as its markers count them (phase 0-6c5s), what the core sends counted
        # for its own markers (0-6c5m)
        self.gate = GatedBus(bus, topics.FROM_SIMULATOR)
        self.bus = CountingBus(self.gate)
        self.core = CoreEngine(self.world, self.clock, self.bus, route_lookup=route_lookup, truth=truth)
        self.events = EventStream(self.bus)
        self.core_tick = CoreTick(self.core, self.bus, self.events)
        self.side = CoreSide(self.core_tick, self.gate, rebuild, bus)

    def run(self, stop: Callable[[], bool], idle_s: float = 0.001) -> None:
        """
        Answer the simulator's markers until `stop()` (the loop of a core in a process of its own). A step
        that raises ends the loop with its error; the caller closes the core.
        """
        while not stop():
            if not self.side.pump():
                time.sleep(idle_s)

    def close(self) -> None:
        """
        The core stops reading: its session's readers, its radar picture, its own. (What it published of
        the session stays on the bus: the one-process engine withdraws it, _end_session.)
        """
        operations = self.world.operations
        if operations is not None:
            operations.close_readers()
        self.side.close()
        self.core_tick.close()
        self.core.close()
