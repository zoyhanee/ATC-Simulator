"""
Day plan on the bus (phase 0-4b3, docs/architecture/21_phase0_engine_split.md
14.4): the session's sorties as PlannedFlight messages on topics.DAY_PLAN,
one instance per callsign, published at the session start.

In training the simulator plays the flight-planning system (편성): the
scenario builds the day plan and hands it to the core (Operations, still
directly: the rest of T12), and the simulator publishes its own copy
(sim.exercise_script.SortiePlan, phase 0-6b4a) here for the console's
strip bay, which shows the sorties not yet airborne (they have no strip
yet). The plan is withdrawn (disposed) with the session.
"""

from __future__ import annotations

from bus import topics, v1

KIND = {"MOA": v1.FlightKind.KIND_MOA, "TEST": v1.FlightKind.KIND_TEST, "TRANSIT": v1.FlightKind.KIND_TRANSIT}


def planned_flight(sortie) -> v1.PlannedFlight:
    """The plan of one sortie (sim.exercise_script.SortiePlan): what was planned, not its state."""
    return v1.PlannedFlight(
        callsign=sortie.callsign,
        category=v1.Category.CAT_MILITARY,
        kind=KIND.get(sortie.kind, v1.FlightKind.KIND_MOA),
        aircraft_type=sortie.aircraft_type or "",
        formation_size=max(0, min(255, int(sortie.formation_size))),
        base_id=sortie.base_id or "",
        planned_moa=sortie.planned_moa or "",
        takeoff_time_s=float(sortie.takeoff_time),
        mission_duration_s=float(sortie.mission_duration_s),
        destination_base=sortie.destination_base,
        handoff_chain=list(sortie.handoff_chain),
        origin="",
        destination="",
        ssr_code=sortie.ssr_code,
        route=[],
        cruise_altitude_ft=None,
        cruise_speed_kt=None,
        encounter_for=None,
        background=bool(sortie.initial_moa_occupant),
        order=None,
    )


class DayPlanPublisher:
    def __init__(self) -> None:
        self._published: dict[str, v1.PlannedFlight] = {}

    def publish(self, bus, sorties) -> None:
        """Publish the session's day plan (after its SessionInfo)."""
        for sortie in sorties:
            plan = planned_flight(sortie)
            self._published[plan.callsign] = plan
            bus.publish(topics.DAY_PLAN, plan)

    def withdraw(self, bus) -> None:
        """The plan ends with the session."""
        for plan in self._published.values():
            bus.dispose(topics.DAY_PLAN, plan)
        self._published.clear()
