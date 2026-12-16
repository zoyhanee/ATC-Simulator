"""
Pseudo-pilot (sim.pilot): flies ClearanceIssued messages.
"""

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from sim.pilot import PseudoPilot

FIX = v1.FixRef(identifier="M10-HL", lat_deg=36.5, lon_deg=128.0, alt_ft=0.0)


def clearance(body: v1.CommandBody, callsign: str = "FALCON A") -> v1.ClearanceIssued:
    return v1.ClearanceIssued(stamp=v1.Stamp(tick=5, time_s=5.0), command_id="5.c1",
                              command=v1.Command(callsign=callsign, body=body), executed_event=None)


def pilot_and_aircraft() -> tuple[PseudoPilot, Aircraft]:
    aircraft = Aircraft(callsign="FALCON A", state=AircraftState(location=Location(36.0, 128.0, 20_000.0)))
    return PseudoPilot(lambda callsign: aircraft if callsign == "FALCON A" else None), aircraft


def test_vectors_levels_and_speeds() -> None:
    pilot, aircraft = pilot_and_aircraft()
    pilot.apply(clearance(v1.CommandBody(heading=v1.HeadingParams(
        heading_deg=250.0, turn_direction=v1.TurnDirection.TURN_RIGHT))))
    pilot.apply(clearance(v1.CommandBody(altitude=v1.AltitudeParams(altitude_ft=24_000.0))))
    pilot.apply(clearance(v1.CommandBody(speed=v1.SpeedParams(ground_speed_kt=None, mach=0.9))))
    s = aircraft.state
    assert (aircraft.nav_mode, s.target_heading, s.turn_direction) == (NavMode.HEADING, 250.0, "R")
    assert (s.target_altitude, s.target_mach, s.cruise_speed) == (24_000.0, 0.9, False)


def test_hold_with_the_present_bearing_as_inbound_course() -> None:
    pilot, aircraft = pilot_and_aircraft()
    pilot.apply(clearance(v1.CommandBody(hold=v1.HoldParams(
        fix=FIX, inbound_course_deg=None, leg_s=60.0, right_turns=True, speed_kt=280.0))))
    assert aircraft.nav_mode is NavMode.HOLD
    assert aircraft.holding.fix_id == "M10-HL"
    assert round(aircraft.holding.inbound_course) == 0          # the fix is due north
    assert aircraft.state.target_speed == 280.0


def test_clearance_for_an_aircraft_not_flying_is_ignored() -> None:
    pilot, aircraft = pilot_and_aircraft()
    pilot.apply(clearance(v1.CommandBody(altitude=v1.AltitudeParams(altitude_ft=1_000.0)), callsign="GONE"))
    assert aircraft.state.target_altitude is None
