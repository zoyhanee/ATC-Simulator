"""
Core flight data: what the system knows each flight was cleared to, and
its fuel estimate (phase 0-3b, docs/architecture/21 5.3, truth bridges
T2 and T15).

The cleared values come only from

* the clearances the core itself issued (ClearanceIssued, the same
  message the simulator's pseudo-pilot flies) - apply_clearance;
* the clearances counterpart positions report (Coordination
  CO_CLEARANCE: the departure clearance, a weapons controller's MOA
  hold, another WAO's or approach's vectors) - apply_reported;
* the flight plan (a civil flight's cruise level and speed) - open().

The fuel estimate is the pilot's last report (CO_PILOT_REPORT) burnt
down one minute per minute, tick by tick - burn().

What the pilot / FMS does on its own is not here: the heading LNAV is
flying (the selected heading of a flight on its route is unknown, only
`direct_to`), the speed a Mach number gives at the present level, the
end of a turn. Imports nothing from the simulator.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bus import v1

TURN = {
    v1.TurnDirection.TURN_SHORTEST: None,
    v1.TurnDirection.TURN_LEFT: "L",
    v1.TurnDirection.TURN_RIGHT: "R",
}
TURN_CODE = {code: turn for turn, code in TURN.items()}
K = v1.CommandKind


@dataclass
class FlightClearance:
    nav: str = "LNAV"                     # LNAV / HEADING / HOLD
    heading: float | None = None          # cleared (radar vector) heading
    turn_direction: str | None = None     # L / R of the last heading clearance
    altitude: float | None = None         # cleared level
    speed_kt: float | None = None         # assigned ground speed
    mach: float | None = None             # assigned Mach
    cruise_speed: bool = False            # normal cruise speed
    direct_to: str = ""                   # fix of a direct clearance
    holding_fix: str = ""
    vertical_speed: float | None = None   # assigned vertical speed (level cancelled)
    fuel_min: float | None = None         # estimate: last pilot report, burnt down
    route: str = ""                       # route / direct fix to resume ("": none); kept over vectors

    def cleared_values(self) -> v1.ClearedValues:
        return v1.ClearedValues(
            heading_deg=self.heading, turn_direction=TURN_CODE[self.turn_direction], altitude_ft=self.altitude,
            speed_kt=self.speed_kt, mach=self.mach, vertical_speed_fpm=self.vertical_speed,
            cruise_speed=self.cruise_speed, direct_to=self.direct_to, holding_fix=self.holding_fix,
        )


@dataclass
class FlightDataStore:
    records: dict = field(default_factory=dict)    # flight id -> FlightClearance

    def clear(self) -> None:
        self.records.clear()

    def get(self, flight_id) -> FlightClearance | None:
        return self.records.get(flight_id)

    def open(self, flight_id, altitude: float | None = None, speed_kt: float | None = None,
             route: str = "") -> FlightClearance:
        """A flight starts (keeps a fuel report that came before the activation)."""
        previous = self.records.get(flight_id)
        record = FlightClearance(altitude=altitude, speed_kt=speed_kt, route=route,
                                 fuel_min=previous.fuel_min if previous is not None else None)
        self.records[flight_id] = record
        return record

    def close(self, flight_id) -> None:
        self.records.pop(flight_id, None)

    def _record(self, flight_id) -> FlightClearance:
        record = self.records.get(flight_id)
        return record if record is not None else self.open(flight_id)

    # -- clearances --------------------------------------------------------

    def apply_clearance(self, flight_id, command: v1.Command) -> None:
        """A flight clearance the core issued (the pseudo-pilot's semantics, sim.pilot)."""
        r = self._record(flight_id)
        body = command.body
        kind, value = body.discriminator, body.value
        if kind == K.CMD_HEADING:
            r.nav, r.holding_fix, r.direct_to = "HEADING", "", ""
            r.heading, r.turn_direction = value.heading_deg, TURN[value.turn_direction]
        elif kind == K.CMD_ALTITUDE:
            r.altitude, r.vertical_speed = value.altitude_ft, None
        elif kind == K.CMD_SPEED:
            r.cruise_speed = False
            if value.mach is not None:
                r.mach = value.mach
            else:
                r.mach, r.speed_kt = None, value.ground_speed_kt
        elif kind == K.CMD_RESUME_CRUISE:
            r.mach, r.cruise_speed = None, True
        elif kind == K.CMD_VERTICAL_SPEED:
            r.altitude, r.vertical_speed = None, value.vertical_speed_fpm
        elif kind == K.CMD_DIRECT_TO:
            r.nav, r.holding_fix, r.heading, r.turn_direction = "LNAV", "", None, None
            r.direct_to = r.route = value.fix.identifier
        elif kind == K.CMD_HOLD:
            r.nav, r.holding_fix, r.heading = "HOLD", value.fix.identifier, None
            if value.speed_kt is not None:
                r.cruise_speed, r.mach, r.speed_kt = False, None, value.speed_kt
        elif kind == K.CMD_RESUME_NAV:
            r.nav, r.holding_fix, r.heading = "LNAV", "", None
        else:
            raise ValueError(f"{kind} is not a flight clearance")

    def apply_reported(self, flight_id, cleared: v1.ClearedValues) -> None:
        """
        A counterpart position's clearance (Coordination CO_CLEARANCE): only
        the values present change.
        """

        r = self._record(flight_id)
        if cleared.heading_deg is not None:
            # a position's vector replaces the flight's own navigation
            r.nav, r.holding_fix, r.direct_to, r.route = "HEADING", "", "", ""
            r.heading, r.turn_direction = cleared.heading_deg, TURN[cleared.turn_direction]
        if cleared.holding_fix:
            r.nav, r.holding_fix, r.heading, r.direct_to = "HOLD", cleared.holding_fix, None, ""
        if cleared.direct_to:
            r.nav, r.direct_to, r.heading, r.holding_fix = "LNAV", cleared.direct_to, None, ""
            r.route = cleared.direct_to
        if cleared.altitude_ft is not None:
            r.altitude, r.vertical_speed = cleared.altitude_ft, None
        if cleared.mach is not None:
            r.mach, r.cruise_speed = cleared.mach, False
        elif cleared.speed_kt is not None:
            r.mach, r.speed_kt, r.cruise_speed = None, cleared.speed_kt, False
        if cleared.cruise_speed:
            r.mach, r.cruise_speed = None, True

    # -- fuel --------------------------------------------------------------

    def report_fuel(self, flight_id, minutes: float) -> None:
        self._record(flight_id).fuel_min = minutes

    def burn(self, dt: float) -> None:
        """One tick of fuel (the estimate burns one minute per minute)."""
        for record in self.records.values():
            if record.fuel_min is not None:
                record.fuel_min = max(0.0, record.fuel_min - dt / 60.0)
