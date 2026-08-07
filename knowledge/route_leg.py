from __future__ import annotations

from dataclasses import dataclass

from knowledge.spatial_entity import SpatialEntity


@dataclass(slots=True)
class RouteLeg:
    """
    Represents a single leg of a route.
    """

    start: SpatialEntity
    
    end: SpatialEntity