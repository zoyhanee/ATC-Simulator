from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.spatial_entity import SpatialEntity
from knowledge.location import Location


@dataclass(slots=True)
class Airport(SpatialEntity):
    """
    Represents an airport in the simulation world.
    """

    icao: str = ""

    iata: str | None = None

    location: Location = field(default_factory=Location)