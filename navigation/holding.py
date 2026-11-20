from __future__ import annotations

from dataclasses import dataclass

from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location
from navigation.heading_math import heading_error


@dataclass(slots=True)
class HoldingPattern:
    """
    Racetrack holding pattern around a fix.

    Phases
    ------
    entry          : direct to the fix
    outbound_turn  : 180 deg turn to the outbound heading
    outbound       : fly outbound for `leg_seconds`
    inbound_turn   : 180 deg turn back to the inbound course
    inbound        : fly direct to the fix
    """

    fix_id: str
    fix: Location
    inbound_course: float
    leg_seconds: float = 60.0
    right_turns: bool = True
    phase: str = "entry"
    timer: float = 0.0
    capture_nm: float = 1.5

    @property
    def outbound_course(self) -> float:
        return (self.inbound_course + 180.0) % 360.0

    @property
    def turn_direction(self) -> str:
        return "R" if self.right_turns else "L"

    def guide(
        self,
        location: Location,
        heading: float,
        dt: float,
    ) -> tuple[float, str | None]:
        """
        Advance the pattern state and return the commanded
        heading and turn direction.
        """

        if self.phase in ("entry", "inbound"):
            if distance_nm(location, self.fix) <= self.capture_nm:
                self.phase = "outbound_turn"
            else:
                return (initial_bearing_deg(location, self.fix), None)

        if self.phase == "outbound_turn":
            if abs(heading_error(heading, self.outbound_course)) <= 2.0:
                self.phase = "outbound"
                self.timer = 0.0
            else:
                return (self.outbound_course, self.turn_direction)

        if self.phase == "outbound":
            self.timer += dt
            if self.timer >= self.leg_seconds:
                self.phase = "inbound_turn"
            else:
                return (self.outbound_course, None)

        if self.phase == "inbound_turn":
            if abs(heading_error(heading, self.inbound_course)) <= 2.0:
                self.phase = "inbound"
            else:
                return (self.inbound_course, self.turn_direction)

        return (initial_bearing_deg(location, self.fix), None)
