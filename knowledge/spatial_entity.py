from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.base_entity import BaseEntity
from knowledge.location import Location


@dataclass(slots=True)
class SpatialEntity(BaseEntity):
    """
    Base class for entities that occupy
    a position in the simulation world.
    """

    location: Location = field(default_factory=Location)