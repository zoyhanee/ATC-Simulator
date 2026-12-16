"""
Simulated traffic - simulator side of flight activation and termination
(phase 0-2 slice C2, docs/architecture/21_phase0_engine_split.md).

The simulator launches the day's flights and takes them away again:

* a sortie takes off (base departure control launches it), or a sortie
  of another unit is already working in its MOA (background occupant);
* a scheduled civil flight enters the area under ACC, and leaves it at
  the end of its route.

It creates / removes the aircraft (ground truth) and tells the
operational core by Coordination messages (`CO_FLIGHT_ACTIVATED`,
`CO_FLIGHT_TERMINATED`, then the departure control's hand-off offer).
The core registers the flight (callsign, hand-off owner, MOA board,
sortie phase, identity, CDCM assessment) - see
Operations.apply_coordination.

It launches the flights of the simulator's own copy of the plan
(sim.exercise_script, T12, phase 0-6b3c; civil plans filed during the
session are read from topics.FLIGHT_PLAN_FILED into it; the transponder replies
with the plan's SSR code, which the simulator allocates, phase 0-6c3c3),
and reads the core's sortie phases, MOA board and departure geometry through
sim.core_view.CoreView to decide when and where a flight starts
(T11/T20, phase 0-6b3b). It keeps its own record of the civil flights it
started (`civil_started`); the core marks its flight plans active when
the activation message arrives.
"""

from __future__ import annotations

from uuid import UUID

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import initial_bearing_deg
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from navigation.holding import HoldingPattern
from operations.position_names import ACC_POSITION, departure_position
from operations.sortie import SortieStatus
from sim.exercise_script import SortiePlan

K = v1.CoordinationKind


def reported_clearance(heading: float | None = None, altitude: float | None = None, holding_fix: str = "",
                       cruise_speed: bool = False, direct_to: str = "") -> v1.ClearedValues:
    """ClearedValues of a position's clearance: only the values given change (IDL CO_CLEARANCE)."""
    return v1.ClearedValues(
        heading_deg=heading, turn_direction=v1.TurnDirection.TURN_SHORTEST, altitude_ft=altitude, speed_kt=None,
        mach=None, vertical_speed_fpm=None, cruise_speed=cruise_speed, direct_to=direct_to,
        holding_fix=holding_fix,
    )


class SimulatedTraffic:
    def __init__(self, operations, script):
        # the simulator's operations (sim.operations.SimulatedOperations)
        self.ops = operations
        # the simulator's own copy of the plan (T12): sorties and civil flights to fly
        self.script = script
        # the core's state, as the simulator may read it (T20)
        self.core = operations.core
        # civil flights started by the simulator: callsign -> aircraft id
        self.civil_started: dict[str, UUID] = {}
        # sorties whose aircraft the simulator has created; the core's sortie status shows
        # them as started only from its next hand-off (phase 0-6c2)
        self.launched: set[str] = set()

    # ------------------------------------------------------------------
    # Military sorties
    # ------------------------------------------------------------------

    def create_military(
        self,
        sortie: SortiePlan,
        location: Location,
        heading: float,
        speed: float | None,
    ) -> Aircraft:
        aircraft = Aircraft(
            id=self.ops.aircraft_id_for(sortie.callsign),
            callsign=sortie.callsign,
            aircraft_type=sortie.aircraft_type,
            category=AircraftCategory.MILITARY,
            formation_size=sortie.formation_size,
            state=AircraftState(location=location, heading=heading),
        )
        self.launched.add(sortie.callsign)
        perf = aircraft.performance
        aircraft.state.ground_speed = speed if speed is not None else perf.cruise_speed_kt
        aircraft.state.target_speed = aircraft.state.ground_speed
        # military: normal cruise speed (cruise Mach) until assigned
        aircraft.state.cruise_speed = True
        aircraft.state.fuel_minutes = perf.endurance_min
        # the transponder replies with the flight plan's SSR code
        aircraft.metadata["transponder_3a"] = sortie.ssr_code
        return aircraft

    # ------------------------------------------------------------------
    # Reports to the core's flight data (phase 0-3b)
    # ------------------------------------------------------------------

    def report_clearance(self, world, position: str, callsign: str, heading: float | None = None,
                         altitude: float | None = None, holding_fix: str = "", cruise_speed: bool = False) -> None:
        """A clearance a simulated position gave (Coordination CO_CLEARANCE)."""
        self.ops.coordination.send(world, K.CO_CLEARANCE, from_position=position, callsign=callsign,
                                   cleared=reported_clearance(heading, altitude, holding_fix, cruise_speed))

    def activate(self, world, aircraft, **fields) -> None:
        """CO_FLIGHT_ACTIVATED with the position where the flight starts (value / value2 = lat / lon)."""
        location = aircraft.state.location
        self.ops.coordination.send(world, K.CO_FLIGHT_ACTIVATED, value=location.latitude, value2=location.longitude,
                                   **fields)

    def report_fuel(self, world, callsign: str, aircraft) -> None:
        """The pilot reports the fuel (minutes) as the flight starts, before its activation (CO_PILOT_REPORT)."""
        if aircraft.state.fuel_minutes is not None:
            self.ops.coordination.send(world, K.CO_PILOT_REPORT, callsign=callsign, value=aircraft.state.fuel_minutes,
                                       text="FUEL")

    def initial_occupants(self, world) -> None:
        """Sorties of other units already working in a MOA at scenario start."""
        core = self.core
        occupants = sorted(
            (s for s in self.script.sorties.values() if s.initial_moa_occupant and s.takeoff_time <= 0.0),
            key=lambda s: s.takeoff_time,
        )
        for sortie in occupants:
            # one occupant per MOA; a later one waits until it is free
            if core.moa_status(core.assigned_moa(sortie.callsign)).occupant is None:
                self.place_occupant(world, sortie)

    def place_late_occupants(self, world) -> None:
        ops, core = self.ops, self.core
        for sortie in self.script.sorties.values():
            if not sortie.initial_moa_occupant or sortie.callsign in self.launched:
                continue
            if core.sortie_status(sortie.callsign) is not SortieStatus.SCHEDULED:
                continue
            if ops.now < sortie.takeoff_time:
                continue
            if core.moa_status(core.assigned_moa(sortie.callsign)).occupant is None:
                self.place_occupant(world, sortie)

    def place_occupant(self, world, sortie: SortiePlan) -> None:
        """
        A sortie of another unit working in a (shared) MOA, owned by
        the weapons controller.
        """

        moa = self.ops.airspace.moas[self.core.assigned_moa(sortie.callsign)]
        aircraft = self.create_military(
            sortie,
            location=Location(
                latitude=moa.center.latitude,
                longitude=moa.center.longitude,
                altitude=moa.mid_altitude_ft,
            ),
            heading=0.0,
            speed=None,
        )
        aircraft.holding = HoldingPattern(
            fix_id=f"{moa.identifier}-C",
            fix=moa.center,
            inbound_course=0.0,
            leg_seconds=120.0,
        )
        aircraft.nav_mode = NavMode.HOLD
        world.add_entity(aircraft)
        self.core.note_moa_filled(moa.identifier, sortie.callsign)
        # the pilot's fuel report, then activated under the MOA's controller: already on its mission
        self.report_fuel(world, sortie.callsign, aircraft)
        self.activate(world, aircraft, from_position=moa.controller_position, callsign=sortie.callsign,
                      base_id=sortie.base_id, moa_id=moa.identifier)
        # the weapons controller's MOA work (core flight data, 0-3b)
        self.report_clearance(world, moa.controller_position, sortie.callsign,
                              holding_fix=aircraft.holding.fix_id, cruise_speed=True)

    def spawn_sorties(self, world) -> None:
        from knowledge.aircraft_performance import get_performance
        from operations.data.korea_mcrc import vfr_altitude

        ops, core = self.ops, self.core
        for sortie in self.script.sorties.values():
            if sortie.callsign in self.launched:
                continue
            if core.sortie_status(sortie.callsign) is not SortieStatus.SCHEDULED:
                continue
            if ops.now < sortie.takeoff_time:
                continue

            base = ops.airspace.bases[sortie.base_id]
            transit = sortie.kind == "TRANSIT"
            if transit:
                destination = ops.airspace.bases[sortie.destination_base]
                target = destination.location
            else:
                target = ops.airspace.moas[core.assigned_moa(sortie.callsign)].entry.location
            location, heading, climb_limit, runway = core.departure_geometry_to(base.identifier, target)
            speed = ops.config.departure_speed_kt
            if transit:
                climb_limit = min(climb_limit, vfr_altitude(initial_bearing_deg(location, target)))
                speed = get_performance(sortie.aircraft_type).cruise_speed_kt
            aircraft = self.create_military(
                sortie,
                location=Location(
                    latitude=location.latitude,
                    longitude=location.longitude,
                    altitude=max(3000.0, climb_limit - 2000.0),
                ),
                heading=heading,
                speed=speed,
            )
            if transit:
                aircraft.metadata["destination"] = destination.icao
                aircraft.metadata["flight_rules"] = "VFR"
            # Assume ~10 minutes of fuel used before hand-off.
            aircraft.state.fuel_minutes = max(
                0.0, aircraft.performance.endurance_min - 10.0
            )
            aircraft.nav_mode = NavMode.HEADING
            aircraft.state.target_heading = heading
            aircraft.state.target_altitude = climb_limit
            world.add_entity(aircraft)

            # base departure control: airborne, then offered to the WAO
            dep = departure_position(base.identifier)
            self.report_fuel(world, sortie.callsign, aircraft)
            self.activate(world, aircraft, from_position=dep, callsign=sortie.callsign,
                          base_id=base.identifier, text=runway or "")
            # departure clearance: initial heading, climb limit, cruise (0-3b)
            self.report_clearance(world, dep, sortie.callsign, heading=heading, altitude=climb_limit,
                                  cruise_speed=True)
            to_position = sortie.handoff_chain[0] if transit and sortie.handoff_chain else base.wao_position
            ops.coordination.send(world, K.CO_HANDOFF_OFFER, from_position=dep, to_position=to_position,
                                  callsign=sortie.callsign)

    # ------------------------------------------------------------------
    # Scheduled civil flights (ACC)
    # ------------------------------------------------------------------

    def spawn_civil(self, world) -> None:
        ops = self.ops
        self.script.read_filed_plans()
        for flight in self.script.civil_flights:
            if flight.callsign in self.civil_started or ops.now < flight.spawn_time:
                continue
            if len(flight.route) < 2:
                continue

            start = flight.route[0].location
            legs = []
            previous = None
            for waypoint in flight.route[1:]:
                legs.append(RouteLeg(start=previous, end=waypoint))
                previous = waypoint

            aircraft = Aircraft(
                id=ops.aircraft_id_for(flight.callsign),
                callsign=flight.callsign,
                aircraft_type=flight.aircraft_type,
                category=AircraftCategory.CIVIL,
                state=AircraftState(
                    location=Location(
                        latitude=start.latitude,
                        longitude=start.longitude,
                        altitude=flight.altitude_ft,
                    ),
                    heading=initial_bearing_deg(start, flight.route[1].location),
                    ground_speed=flight.speed_kt,
                    target_speed=flight.speed_kt,
                    target_altitude=flight.altitude_ft,
                ),
                navigation=RouteNavigation(route=Route(legs=legs)),
            )
            if flight.destination:
                aircraft.metadata["destination"] = flight.destination
            if flight.origin:
                aircraft.metadata["origin"] = flight.origin
            if flight.metadata:
                aircraft.metadata.update(flight.metadata)
            aircraft.metadata["transponder_3a"] = flight.ssr_code
            world.add_entity(aircraft)
            self.civil_started[flight.callsign] = aircraft.id
            self.activate(world, aircraft, from_position=ACC_POSITION, callsign=flight.callsign)

    def complete_civil(self, world) -> None:
        ops = self.ops
        for flight in self.script.civil_flights:
            aircraft_id = self.civil_started.get(flight.callsign)
            if aircraft_id is None:
                continue
            aircraft = world.get_entity(aircraft_id)
            if not isinstance(aircraft, Aircraft):
                continue
            navigation = aircraft.navigation
            if isinstance(navigation, RouteNavigation) and navigation.completed():
                world.remove_entity(aircraft.id)
                ops.coordination.send(world, K.CO_FLIGHT_TERMINATED, from_position=ACC_POSITION,
                                      callsign=flight.callsign, text="left sector")
