from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.location import Location


@dataclass(slots=True)
class AircraftState:
    """
    Represents the dynamic state of an aircraft.

    This object changes continuously during the simulation.
    """

    location: Location = field(default_factory=Location)

    heading: float = 0.0

    ground_speed: float = 0.0

    vertical_speed: float = 0.0