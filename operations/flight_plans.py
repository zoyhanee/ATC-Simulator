"""
Flight plans filed with the core (phase 0-3e): civil plans that arrive
after the session start as PlannedFlight messages on topics.DAY_PLAN -
in training the separation-training encounters (sim.encounters). The
core adds them to its civil flight plans; a plan whose callsign it
already has is ignored. Filed twice before the core reads it, the later
one counts, and a plan withdrawn (disposed) before then is dropped. The
filer withdraws its plans when the session is reset, so that a core of
the next session (a late joiner of the TRANSIENT_LOCAL topic under DDS)
does not file them again. Military plans and the civil plans of the
session start are still given to Operations directly. The simulator
reads the same messages into its own copy of the plan
(sim.exercise_script) to fly them. A plan comes with the SSR code the
filer allocated (phase 0-6c3c3) and the core correlates its tracks by
it (operations.ssr.SsrCodes.adopt); one without a code, or with a code
the core cannot take, gets one of the core's.
"""

from __future__ import annotations

from bus import Disposed, topics, v1
from knowledge.location import Location
from knowledge.waypoint import Waypoint


class FlightPlanInbox:
    def __init__(self, operations) -> None:
        self.operations = operations
        self._reader = None

    def attach(self, bus) -> None:
        self._reader = bus.reader(topics.DAY_PLAN)

    def detach(self) -> None:
        """Stop reading the bus (the session ended on a bus that outlives it, phase 0-4d2)."""
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def reset(self) -> None:
        if self._reader is not None:
            self._reader.take()

    def update(self) -> None:
        """Add the civil plans received this tick, the last one per callsign, in the order they came."""
        if self._reader is None:
            return
        received: dict[str, v1.PlannedFlight] = {}
        for message in self._reader.take():
            if isinstance(message, Disposed):
                received.pop(message.message.callsign, None)
            else:
                received[message.callsign] = message
        for plan in received.values():
            if plan.category is v1.Category.CAT_CIVIL:
                self._file_civil(plan)

    def _file_civil(self, plan: v1.PlannedFlight) -> None:
        from operations.operations import CivilFlight

        ops = self.operations
        if any(f.callsign == plan.callsign for f in ops.civil_flights):
            return
        if len(plan.route) < 2 or plan.cruise_altitude_ft is None or plan.cruise_speed_kt is None:
            return                                   # not a plan the core can clear
        if plan.ssr_code is None or not ops.ssr.adopt(plan.callsign, plan.ssr_code, military=False):
            # filed without a code the core can take: one of its own (the filer, allocating in the
            # same order, gives its copy the same one)
            ops.ssr.assign(plan.callsign, military=False)
        ops.civil_flights.append(CivilFlight(
            callsign=plan.callsign,
            aircraft_type=plan.aircraft_type,
            spawn_time=plan.takeoff_time_s,
            route=[Waypoint(identifier=p.identifier, location=Location(latitude=p.lat_deg, longitude=p.lon_deg))
                   for p in plan.route],
            altitude_ft=plan.cruise_altitude_ft,
            speed_kt=plan.cruise_speed_kt,
            origin=plan.origin or None,
            destination=plan.destination or None,
            metadata={"encounter_for": plan.encounter_for} if plan.encounter_for else None,
        ))
