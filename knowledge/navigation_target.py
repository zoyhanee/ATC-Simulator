from __future__ import annotations

from dataclasses import dataclass, field
from knowledge.location import Location


@dataclass(slots=True)
class NavigationTarget:
    """
    Represents a navigational target in the simulation.

    A navigation target may represent a waypoint,
    airport, runway, visual reference point,
    or any other destination.
    """

    identifier: str

    location: Location = field(default_factory=Location)