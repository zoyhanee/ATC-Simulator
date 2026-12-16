"""
Flight plans filed with the core (phase 0-3e): civil plans that arrive
after the session start - in training the separation-training
encounters (sim.encounters). Since phase 0-6c3c3b the simulator sends a
filed plan on topics.FLIGHT_PLAN_FILED with its place in the tick
(v1.SimOrder) and the core files it at that step of its own order
(runtime.simulator_link), as it takes the simulator's other messages:
a topic without a key, so the lockstep counts it (topics.DAY_PLAN keeps
one plan per callsign and is the consoles' copy of the plan). The core
adds a plan to its civil flight plans in the order they were filed; a
plan whose callsign it already has, a military plan and a plan it
cannot clear (no route of two points, level or speed) are ignored. The
military plans and the civil plans of the session start are still given
to Operations directly. The simulator reads the same messages into its
own copy of the plan (sim.exercise_script) to fly them. A plan comes
with the SSR code the filer allocated (phase 0-6c3c3) and the core
correlates its tracks by it (operations.ssr.SsrCodes.adopt); one
without a code, or with a code the core cannot take, gets one of the
core's.
"""

from __future__ import annotations

from bus import v1
from knowledge.location import Location
from knowledge.waypoint import Waypoint


class FlightPlans:
    def __init__(self, operations) -> None:
        self.operations = operations

    def file(self, plan: v1.PlannedFlight) -> None:
        """File a plan sent during the session (a civil one the core can clear and has not yet)."""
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
