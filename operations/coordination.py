"""
Coordination link (phase 0-2 slice C, docs/architecture/21_phase0_engine_split.md).

The simulated counterpart positions (sim.positions: base departure
control, weapons controllers / area positions, the other WAOs and
approach on a transit chain) act on the operational state only through
Coordination messages, and so does the instructor setting a base's
runway or surface wind (sim.host, origin ORIGIN_INSTRUCTOR, phase 0-6b3d):

    sim.operations.CoordinationSender --Coordination (bus)--> runtime.simulator_link.SimulatorLink
                                    --> CoordinationLink.apply --> Operations.apply_coordination

This is the core's side: it applies the messages. The core takes them
with the simulator's events at their place in the tick (the message's
`order`, phase 0-6c3b2), so state changes and events keep the order they
had before the split. In operations the same messages come from the
neighbouring systems or are entered by the controller.

Message fields: from_position = the position that sends it (the one that
offers, accepts, reports); to_position = the receiving position of an
offer; callsign = the flight; moa_id; base_id; value / value2 = times (s),
a start position, or a wind (direction deg, speed kt; CO_SURFACE_WIND);
text = a reason or a runway (CO_ACTIVE_RUNWAY, empty: back to the wind);
cleared = a position's clearance (CO_CLEARANCE, phase 0-3b).
"""

from __future__ import annotations

from collections import Counter


class CoordinationLink:
    def __init__(self, operations):
        self.operations = operations
        self.bus = None
        self.stats: Counter = Counter()

    def attach(self, bus) -> None:
        """The session's bus (the core's operations publish on it)."""
        self.bus = bus

    def apply(self, world, message) -> None:
        """Apply a coordination message that has come."""
        self.stats[message.kind.name] += 1
        self.operations.apply_coordination(world, message)
