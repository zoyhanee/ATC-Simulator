"""
Coordination link (phase 0-2 slice C, docs/architecture/21_phase0_engine_split.md).

The simulated counterpart positions (sim.positions: base departure
control, weapons controllers / area positions, the other WAOs and
approach on a transit chain) act on the operational state only through
Coordination messages, and so does the instructor setting a base's
runway or surface wind (sim.host, origin ORIGIN_INSTRUCTOR, phase 0-6b3d):

    sim.operations.CoordinationSender --Coordination (bus)--> CoordinationLink.receive
                                                              --> Operations.apply_coordination

This is the core's side: it reads the messages and applies them. In one
process the coordinator lets the core take a message as soon as it is
sent (CoordinationSender.deliver), so state changes and events keep the
order they had before the split. In operations the same messages come
from the neighbouring systems or are entered by the controller.

Message fields: from_position = the position that sends it (the one that
offers, accepts, reports); to_position = the receiving position of an
offer; callsign = the flight; moa_id; base_id; value / value2 = times (s),
a start position, or a wind (direction deg, speed kt; CO_SURFACE_WIND);
text = a reason or a runway (CO_ACTIVE_RUNWAY, empty: back to the wind);
cleared = a position's clearance (CO_CLEARANCE, phase 0-3b).
"""

from __future__ import annotations

from collections import Counter

from bus import topics


class CoordinationLink:
    def __init__(self, operations):
        self.operations = operations
        self.bus = None
        self._reader = None
        self.stats: Counter = Counter()

    def attach(self, bus) -> None:
        self.bus = bus
        self._reader = bus.reader(topics.COORDINATION)

    def detach(self) -> None:
        """Stop reading the bus (the session ended on a bus that outlives it, phase 0-4d2)."""
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def receive(self, world) -> None:
        """Apply the coordination messages that have come, in the order they were sent."""
        if self._reader is None:
            return
        for received in self._reader.take():
            self.stats[received.kind.name] += 1
            self.operations.apply_coordination(world, received)
