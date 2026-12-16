"""
Pseudo-pilot - simulator side of the command boundary
(docs/architecture/21_phase0_engine_split.md, slice B).

The operational core validates and records a clearance; in training the
simulator's pseudo-pilot flies it (ClearanceIssued). In operations the
controller speaks it on the radio and no pseudo-pilot runs.

The pilot functions below are the only code that turns a clearance into
aircraft targets (cleared level, selected heading, speed, navigation,
holding); the legacy command classes call them too. The pilot finds the
aircraft a clearance names by the core's callsign of the flight
(FlyingAircraft, through sim.core_view.CoreView, phase 0-6b3d).
"""

from __future__ import annotations

from collections.abc import Callable

from bus import v1
from knowledge.geodesy import initial_bearing_deg
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint
from navigation.holding import HoldingPattern
from sim.core_view import CoreView

# -- pilot actions ---------------------------------------------------------


def fly_heading(aircraft, heading: float, turn_direction: str | None) -> None:
    """Radar vector: HEADING mode, stop following the navigation."""
    aircraft.nav_mode = NavMode.HEADING
    aircraft.holding = None
    aircraft.state.target_heading = heading
    aircraft.state.turn_direction = turn_direction


def climb_descend(aircraft, altitude: float) -> None:
    aircraft.state.target_altitude = altitude


def assign_speed(aircraft, ground_speed: float | None, mach: float | None) -> None:
    state = aircraft.state
    state.cruise_speed = False
    if mach is not None:
        state.target_mach = mach
    else:
        state.target_mach = None
        state.target_speed = ground_speed


def resume_cruise(aircraft) -> None:
    aircraft.state.target_mach = None
    aircraft.state.cruise_speed = True


def assign_vertical_speed(aircraft, vertical_speed: float) -> None:
    """Keep this vertical speed: the cleared level is cancelled."""
    aircraft.state.target_altitude = None
    aircraft.state.vertical_speed = vertical_speed


def direct_to(aircraft, fix: Waypoint) -> None:
    aircraft.navigation = RouteNavigation(
        route=Route(legs=[RouteLeg(start=None, end=fix)]),
    )
    aircraft.nav_mode = NavMode.LNAV
    aircraft.holding = None
    aircraft.state.turn_direction = None


def resume_navigation(aircraft) -> None:
    aircraft.nav_mode = NavMode.LNAV
    aircraft.holding = None


def hold(aircraft, fix: Waypoint, inbound_course: float | None, leg_seconds: float, right_turns: bool,
         speed: float | None) -> None:
    """Racetrack at a fix; no inbound course: the present bearing to the fix."""
    inbound = inbound_course
    if inbound is None:
        inbound = initial_bearing_deg(
            aircraft.state.location,
            fix.location,
        )
    aircraft.holding = HoldingPattern(
        fix_id=fix.identifier,
        fix=fix.location,
        inbound_course=inbound % 360.0,
        leg_seconds=leg_seconds,
        right_turns=right_turns,
    )
    aircraft.nav_mode = NavMode.HOLD
    if speed is not None:
        aircraft.state.cruise_speed = False
        aircraft.state.target_mach = None
        aircraft.state.target_speed = speed


# -- messages --------------------------------------------------------------

TURN_DIRECTIONS = {
    v1.TurnDirection.TURN_SHORTEST: None,
    v1.TurnDirection.TURN_LEFT: "L",
    v1.TurnDirection.TURN_RIGHT: "R",
}

FLIGHT_KINDS = frozenset({
    v1.CommandKind.CMD_HEADING, v1.CommandKind.CMD_ALTITUDE, v1.CommandKind.CMD_SPEED,
    v1.CommandKind.CMD_RESUME_CRUISE, v1.CommandKind.CMD_VERTICAL_SPEED, v1.CommandKind.CMD_DIRECT_TO,
    v1.CommandKind.CMD_HOLD, v1.CommandKind.CMD_RESUME_NAV,
})


def waypoint(fix: v1.FixRef) -> Waypoint:
    return Waypoint(identifier=fix.identifier, location=Location(fix.lat_deg, fix.lon_deg, fix.alt_ft))


class FlyingAircraft:
    """
    The simulated aircraft a clearance's callsign names (the resolve of
    PseudoPilot, phase 0-6b3d): the aircraft of the flight the core calls
    so (sim.core_view.CoreView, the FlightStrip's callsign; an aircraft the
    core has no callsign for goes by its id's first 8 hex digits). Without
    an operational core (engine unit tests) its own callsign (T9). The
    first one on a duplicate. `core_view`: the simulator's copy of the
    core's state now (sim.engine.SimulatorEngine.core_view; None without
    a session's operations).
    """

    def __init__(self, world, core_view: Callable[[], CoreView | None]):
        self.world = world
        self.core_view = core_view

    def __call__(self, callsign: str):
        world = self.world
        core = self.core_view()
        for aircraft in world.aircraft():
            named = core.callsign(aircraft.id) if core is not None else aircraft.callsign
            if (named or str(aircraft.id)[:8]) == callsign:
                return aircraft
        return None


class PseudoPilot:
    """
    Flies the clearances of ClearanceIssued messages. `resolve(callsign)`
    gives the simulated aircraft a clearance is for (None: not flying).
    """

    def __init__(self, resolve):
        self.resolve = resolve

    def apply(self, clearance: v1.ClearanceIssued):
        """Fly the clearance; the aircraft that flies it (None: none is flying under its callsign)."""
        command = clearance.command
        aircraft = self.resolve(command.callsign)
        if aircraft is None:
            return None
        body = command.body
        kind = body.discriminator
        value = body.value
        if kind == v1.CommandKind.CMD_HEADING:
            fly_heading(aircraft, value.heading_deg, TURN_DIRECTIONS[value.turn_direction])
        elif kind == v1.CommandKind.CMD_ALTITUDE:
            climb_descend(aircraft, value.altitude_ft)
        elif kind == v1.CommandKind.CMD_SPEED:
            assign_speed(aircraft, value.ground_speed_kt, value.mach)
        elif kind == v1.CommandKind.CMD_RESUME_CRUISE:
            resume_cruise(aircraft)
        elif kind == v1.CommandKind.CMD_VERTICAL_SPEED:
            assign_vertical_speed(aircraft, value.vertical_speed_fpm)
        elif kind == v1.CommandKind.CMD_DIRECT_TO:
            direct_to(aircraft, waypoint(value.fix))
        elif kind == v1.CommandKind.CMD_HOLD:
            hold(aircraft, waypoint(value.fix), value.inbound_course_deg, value.leg_s, value.right_turns,
                 value.speed_kt)
        elif kind == v1.CommandKind.CMD_RESUME_NAV:
            resume_navigation(aircraft)
        else:
            raise ValueError(f"{kind} is not a flight clearance")
        return aircraft
