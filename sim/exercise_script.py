"""
Exercise script - the simulator's own copy of the session's plan
(T12, phase 0-6b3c, docs/architecture/21_phase0_engine_split.md).

The scenario builds one plan: the day's sorties, the scheduled civil
flights and the scripted MOA delays. The core (operations.Operations)
keeps its flight plans from it and changes them as the session runs
(phase, owner, MOA, CDCM, ...). The simulator flies from this copy
instead: what was planned and the disruptions it plays (a mission
overrun, a MOA delay). It is a separate copy made when the session is
built, so the core's changes to its plans do not reach it, and it holds
no state of a flight - the simulator reads that through
sim.core_view.CoreView. The simulator also files the console's day plan
from it (sim.day_plan, phase 0-6b4a).

Civil plans filed after the start (sim.encounters) come in as
PlannedFlight messages on topics.DAY_PLAN, read by the simulator as by
the core (operations.flight_plans): the last plan per callsign of a
tick counts, a withdrawn one is dropped, a callsign already planned and
a plan without a route of two points, a level or a speed are ignored.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from bus import Disposed, topics, v1
from knowledge.location import Location
from knowledge.waypoint import Waypoint

if TYPE_CHECKING:
    from operations.operations import DelayInjection


@dataclass(frozen=True, slots=True)
class SortiePlan:
    """What the simulator flies and files (the console's day plan) of one planned sortie (operations.sortie.Sortie)."""

    callsign: str
    base_id: str
    aircraft_type: str
    formation_size: int
    # the MOA (or test area) the unit planned; the core assigns the one it works in
    planned_moa: str
    takeoff_time: float
    mission_duration_s: float
    # MOA / TEST / TRANSIT; a transit flies to destination_base along handoff_chain
    kind: str
    destination_base: str | None
    handoff_chain: tuple[str, ...]
    # a sortie of another unit already working in its MOA at the start
    initial_moa_occupant: bool
    # the weapons controller reports overrun_s more in the MOA, overrun_notice_s before the release
    overrun_s: float
    overrun_notice_s: float

    @classmethod
    def of(cls, sortie) -> SortiePlan:
        return cls(
            callsign=sortie.callsign,
            base_id=sortie.base_id,
            aircraft_type=sortie.aircraft_type,
            formation_size=sortie.formation_size,
            planned_moa=sortie.planned_moa,
            takeoff_time=sortie.takeoff_time,
            mission_duration_s=sortie.mission_duration_s,
            kind=sortie.kind,
            destination_base=sortie.destination_base,
            handoff_chain=tuple(sortie.handoff_chain),
            initial_moa_occupant=sortie.initial_moa_occupant,
            overrun_s=sortie.overrun_s,
            overrun_notice_s=sortie.overrun_notice_s,
        )


@dataclass(frozen=True, slots=True)
class CivilPlan:
    """What the simulator flies of one civil flight plan (operations.operations.CivilFlight)."""

    callsign: str
    aircraft_type: str
    spawn_time: float
    route: tuple[Waypoint, ...]
    altitude_ft: float
    speed_kt: float
    origin: str | None = None
    destination: str | None = None
    # copied to the aircraft's metadata (e.g. encounter_for)
    metadata: dict | None = None

    @classmethod
    def of(cls, flight) -> CivilPlan:
        return cls(
            callsign=flight.callsign,
            aircraft_type=flight.aircraft_type,
            spawn_time=flight.spawn_time,
            route=tuple(copy.deepcopy(flight.route)),
            altitude_ft=flight.altitude_ft,
            speed_kt=flight.speed_kt,
            origin=flight.origin,
            destination=flight.destination,
            metadata=dict(flight.metadata) if flight.metadata else None,
        )

    @classmethod
    def filed(cls, plan: v1.PlannedFlight) -> CivilPlan | None:
        """The plan of a filed PlannedFlight, or None when it cannot be flown (no route, level or speed)."""
        if len(plan.route) < 2 or plan.cruise_altitude_ft is None or plan.cruise_speed_kt is None:
            return None
        return cls(
            callsign=plan.callsign,
            aircraft_type=plan.aircraft_type,
            spawn_time=plan.takeoff_time_s,
            route=tuple(Waypoint(identifier=p.identifier, location=Location(latitude=p.lat_deg, longitude=p.lon_deg))
                        for p in plan.route),
            altitude_ft=plan.cruise_altitude_ft,
            speed_kt=plan.cruise_speed_kt,
            origin=plan.origin or None,
            destination=plan.destination or None,
            metadata={"encounter_for": plan.encounter_for} if plan.encounter_for else None,
        )


class ExerciseScript:
    def __init__(self, sorties, civil_flights, delays) -> None:
        self.sorties: dict[str, SortiePlan] = {s.callsign: SortiePlan.of(s) for s in sorties}
        self.civil_flights: list[CivilPlan] = [CivilPlan.of(f) for f in civil_flights]
        # scripted MOA delays (operations.operations.DelayInjection), in the scenario's order
        self.delays: list[DelayInjection] = [replace(delay) for delay in delays]
        self._reader = None

    def attach(self, bus) -> None:
        self._reader = bus.reader(topics.DAY_PLAN)

    def detach(self) -> None:
        """Stop reading the bus (the session ended on a bus that outlives it)."""
        if self._reader is not None:
            self._reader.close()
            self._reader = None

    def read_filed_plans(self) -> None:
        """Add the civil plans filed since the last read, the last one per callsign, in the order they came."""
        if self._reader is None:
            return
        received: dict[str, v1.PlannedFlight] = {}
        for message in self._reader.take():
            if isinstance(message, Disposed):
                received.pop(message.message.callsign, None)
            else:
                received[message.callsign] = message
        for plan in received.values():
            if plan.category is not v1.Category.CAT_CIVIL:
                continue
            if any(f.callsign == plan.callsign for f in self.civil_flights):
                continue
            civil = CivilPlan.filed(plan)
            if civil is not None:
                self.civil_flights.append(civil)
