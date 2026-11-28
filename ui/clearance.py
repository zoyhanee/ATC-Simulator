"""
Clearance composer: the WAO's instructions to the selected aircraft.

A WAO vectors fighters with heading, altitude and speed. The fields
start at the aircraft's current clearance; changes are pending
(yellow) until SEND, which issues them as one transmission:

    FALCON A, TURN LEFT HEADING 270, CLIMB AND MAINTAIN FL250,
    MAINTAIN MACH .85

* HDG  : -10/-5/+5/+10, L/R forced turn, PICK (click a point on the
         scope -> heading to it), type with H (e.g. 270, L270, 090R)
* ALT  : -10/-1/+1/+10 (x1 000 ft), type with A (FL, e.g. 250, or ft)
* SPD  : Mach for fighters (+-0.01) or knots (+-10), KT/M toggle,
         CRZ = resume normal speed (cruise Mach); type with S
         (M85 / .85 -> Mach, 450 -> knots)
* mouse wheel over a value nudges it; Enter sends, Esc clears

Fighters turn at 60 deg of bank and keep their cruise Mach unless a
speed is assigned (knowledge.aircraft_performance).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from knowledge.atmosphere import kt_to_mach, mach_to_kt
from knowledge.geodesy import initial_bearing_deg
from navigation.heading_math import heading_error

TRANSITION_ALTITUDE_FT = 14000.0


def fmt_level(altitude_ft: float) -> str:
    if altitude_ft >= TRANSITION_ALTITUDE_FT:
        return f"FL{int(round(altitude_ft / 100.0)):03d}"
    return f"{int(round(altitude_ft / 100.0)) * 100:,} FT"



@dataclass
class ClearanceComposer:
    aircraft_id: object | None = None
    heading: float | None = None
    turn: str | None = None
    altitude: float | None = None
    speed_kt: float | None = None
    mach: float | None = None
    cruise: bool = False
    unit: str = "M"                    # speed display / nudge unit: M or KT
    picking: bool = False
    # objective of the clearance for the decision record (None: inferred)
    intent: str | None = None
    rects: dict = field(default_factory=dict)

    # -- binding --------------------------------------------------------

    def bind(self, aircraft) -> None:
        aircraft_id = aircraft.id if aircraft is not None else None
        if aircraft_id != self.aircraft_id:
            self.clear()
            self.aircraft_id = aircraft_id
            if aircraft is not None:
                self.unit = "M" if aircraft.performance.cruise_mach is not None else "KT"

    def clear(self) -> None:
        self.heading = self.turn = self.altitude = self.speed_kt = self.mach = None
        self.cruise = False
        self.picking = False
        self.intent = None

    @property
    def pending(self) -> bool:
        return any(v is not None for v in (self.heading, self.altitude, self.speed_kt, self.mach)) or self.cruise

    # -- current values -------------------------------------------------

    @staticmethod
    def current_heading(aircraft) -> float:
        state = aircraft.state
        return state.target_heading if state.target_heading is not None else state.heading

    @staticmethod
    def current_altitude(aircraft) -> float:
        state = aircraft.state
        return state.target_altitude if state.target_altitude is not None else state.location.altitude

    @staticmethod
    def current_speed_kt(aircraft) -> float:
        state = aircraft.state
        return state.target_speed if state.target_speed is not None else state.ground_speed

    def shown_heading(self, aircraft) -> float:
        return self.heading if self.heading is not None else self.current_heading(aircraft)

    def shown_altitude(self, aircraft) -> float:
        return self.altitude if self.altitude is not None else self.current_altitude(aircraft)

    def shown_speed(self, aircraft) -> tuple[float, float]:
        """(knots, Mach) of the pending or current speed."""
        altitude = aircraft.state.location.altitude
        if self.mach is not None:
            return mach_to_kt(self.mach, altitude), self.mach
        if self.speed_kt is not None:
            return self.speed_kt, kt_to_mach(self.speed_kt, altitude)
        if self.cruise:
            kt = aircraft.performance.cruise_speed_at(altitude)
            return kt, kt_to_mach(kt, altitude)
        state = aircraft.state
        if state.target_mach is not None:
            return mach_to_kt(state.target_mach, altitude), state.target_mach
        kt = self.current_speed_kt(aircraft)
        return kt, kt_to_mach(kt, altitude)

    # -- editing --------------------------------------------------------

    def nudge_heading(self, aircraft, delta: float) -> None:
        base = self.shown_heading(aircraft)
        value = round((base + delta) / 5.0) * 5.0 if abs(delta) >= 5 else base + delta
        self.heading = value % 360.0 or 360.0

    def set_turn(self, direction: str | None) -> None:
        self.turn = None if self.turn == direction else direction
        if self.heading is None and self.turn is not None and self.aircraft_id is not None:
            pass

    def nudge_altitude(self, aircraft, delta_ft: float) -> None:
        base = round(self.shown_altitude(aircraft) / 1000.0) * 1000.0
        ceiling = aircraft.performance.service_ceiling_ft
        self.altitude = min(ceiling, max(1000.0, base + delta_ft))

    def nudge_speed(self, aircraft, steps: int) -> None:
        kt, mach = self.shown_speed(aircraft)
        perf = aircraft.performance
        altitude = aircraft.state.location.altitude
        self.cruise = False
        if self.unit == "M":
            value = round(mach * 100.0 + steps) / 100.0
            low, high = kt_to_mach(perf.min_speed_kt, altitude), kt_to_mach(perf.max_speed_kt, altitude)
            self.mach, self.speed_kt = min(high, max(low, value)), None
        else:
            value = round(kt / 10.0 + steps) * 10.0
            self.speed_kt, self.mach = min(perf.max_speed_kt, max(perf.min_speed_kt, value)), None

    def toggle_unit(self, aircraft) -> None:
        kt, mach = self.shown_speed(aircraft)
        self.unit = "KT" if self.unit == "M" else "M"
        if self.mach is not None or self.speed_kt is not None:
            if self.unit == "M":
                self.mach, self.speed_kt = round(mach, 2), None
            else:
                self.speed_kt, self.mach = round(kt / 10.0) * 10.0, None

    def set_cruise(self) -> None:
        self.cruise = True
        self.speed_kt = self.mach = None

    def pick(self, aircraft, latitude: float, longitude: float, origin=None) -> None:
        """Heading from the aircraft (its observed position) to a point."""
        from knowledge.location import Location

        start = origin if origin is not None else aircraft.state.location
        bearing = initial_bearing_deg(start, Location(latitude, longitude))
        self.heading = (round(bearing / 5.0) * 5.0) % 360.0 or 360.0
        self.picking = False

    def apply_text(self, aircraft, field_name: str, text: str) -> bool:
        """Typed entry of a field; returns False when it cannot be read."""
        text = text.strip().upper()
        if not text:
            return False
        try:
            if field_name == "HDG":
                direction = None
                if text[-1] in "LR":
                    direction, text = text[-1], text[:-1]
                if text and text[0] in "LR":
                    direction, text = text[0], text[1:]
                self.heading = float(text) % 360.0 or 360.0
                self.turn = direction
            elif field_name == "FL":
                value = float(text)
                self.altitude = value * 100.0 if value < 1000 else value
            elif field_name == "SPD":
                if text.startswith("M") or "." in text:
                    value = float(text.lstrip("M"))
                    self.mach = value / 100.0 if value >= 3 else value
                    self.speed_kt, self.unit = None, "M"
                else:
                    value = float(text)
                    if value < 100 and self.unit == "M":
                        self.mach, self.speed_kt = value / 100.0, None
                    else:
                        self.speed_kt, self.mach, self.unit = value, None, "KT"
                self.cruise = False
            else:
                return False
        except ValueError:
            return False
        return True

    # -- output ---------------------------------------------------------

    def commands(self, aircraft, issuer: str | None) -> list:
        commands = []
        if self.heading is not None:
            commands.append(HeadingCommand(aircraft_id=aircraft.id, heading=self.heading % 360.0,
                                           turn_direction=self.turn, issuer=issuer))
        if self.altitude is not None:
            commands.append(AltitudeCommand(aircraft_id=aircraft.id, altitude=self.altitude, issuer=issuer))
        if self.cruise:
            commands.append(ResumeCruiseCommand(aircraft_id=aircraft.id, issuer=issuer))
        elif self.mach is not None:
            commands.append(SpeedCommand(aircraft_id=aircraft.id, mach=round(self.mach, 2), issuer=issuer))
        elif self.speed_kt is not None:
            commands.append(SpeedCommand(aircraft_id=aircraft.id, ground_speed=self.speed_kt, issuer=issuer))
        return commands

    def phraseology(self, aircraft) -> str:
        """R/T text of the pending clearance (English, ICAO style)."""
        parts = []
        state = aircraft.state
        if self.heading is not None:
            target = self.heading % 360.0
            direction = self.turn
            if direction is None:
                error = heading_error(state.heading, target)
                direction = None if abs(error) < 3 else ("R" if error > 0 else "L")
            word = {"L": "TURN LEFT HEADING", "R": "TURN RIGHT HEADING"}.get(direction, "FLY HEADING")
            parts.append(f"{word} {int(round(target)) % 360 or 360:03d}")
        if self.altitude is not None:
            current = state.location.altitude
            verb = "CLIMB AND MAINTAIN" if self.altitude > current + 200 else (
                "DESCEND AND MAINTAIN" if self.altitude < current - 200 else "MAINTAIN")
            parts.append(f"{verb} {fmt_level(self.altitude)}")
        if self.cruise:
            parts.append("RESUME NORMAL SPEED")
        elif self.mach is not None:
            parts.append(f"MAINTAIN MACH {f'{self.mach:.2f}'.lstrip('0')}")
        elif self.speed_kt is not None:
            parts.append(f"MAINTAIN {self.speed_kt:.0f} KNOTS")
        if not parts:
            return ""
        return f"{aircraft.callsign}, " + ", ".join(parts)
