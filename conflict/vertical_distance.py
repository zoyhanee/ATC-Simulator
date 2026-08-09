from __future__ import annotations

from knowledge.location import Location


def vertical_distance_ft(
    first: Location,
    second: Location,
) -> float:
    """
    Calculate the vertical distance between two locations in feet.
    """

    return abs(
        first.altitude - second.altitude,
    )