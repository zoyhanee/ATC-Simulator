from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.spatial_entity import SpatialEntity
from knowledge.location import Location


@dataclass(slots=True)
class Waypoint(SpatialEntity):
    """
    Represents a published waypoint.
    """

    identifier: str = ""

    location: Location = field(default_factory=Location)