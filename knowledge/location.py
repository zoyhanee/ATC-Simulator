from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, frozen=True)
class Location:
    """
    Represents a geographic position.

    This is a Value Object and should be immutable.
    """

    latitude: float = 0.0
    longitude: float = 0.0
    altitude: float = 0.0