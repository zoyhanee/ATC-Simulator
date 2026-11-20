from __future__ import annotations

from knowledge.geodesy import EARTH_RADIUS_NM, distance_nm
from knowledge.location import Location

__all__ = ["EARTH_RADIUS_NM", "horizontal_distance_nm"]


def horizontal_distance_nm(
    first: Location,
    second: Location,
) -> float:
    """
    Great-circle horizontal distance in nautical miles.
    """

    return distance_nm(first, second)
