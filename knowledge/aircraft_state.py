from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field

from knowledge.location import Location


@dataclass(slots=True)
class AircraftState:
    """
    Dynamic state of an aircraft.

    Actual values (location, heading, ground_speed, vertical_speed)
    are changed only by AircraftDynamics. Commands set the target_*
    values; the dynamics move the actual values toward the targets
    within the aircraft performance limits.

    Units: altitude ft, heading deg true, speed kt,
    vertical speed ft/min, fuel minutes.
    """

    location: Location = field(default_factory=Location)

    heading: float = 0.0

    ground_speed: float = 0.0

    vertical_speed: float = 0.0

    # Cleared / selected targets (None = maintain current value)
    target_heading: float | None = None

    target_altitude: float | None = None

    target_speed: float | None = None

    # Assigned Mach (overrides target_speed; converted with altitude)
    target_mach: float | None = None

    # True: keep the type's normal cruise speed (cruise Mach) - the
    # default for military aircraft until a speed is assigned
    cruise_speed: bool = False

    # "L" / "R" forces the turn direction, None = shortest turn
    turn_direction: str | None = None

    # Remaining endurance in minutes (None = not modelled)
    fuel_minutes: float | None = None

    def copy(self) -> "AircraftState":
        """Independent copy (all fields are immutable values)."""
        return copy(self)

    def __deepcopy__(self, memo) -> "AircraftState":
        return copy(self)
