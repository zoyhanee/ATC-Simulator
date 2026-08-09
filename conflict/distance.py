from __future__ import annotations

import math

from knowledge.location import Location


EARTH_RADIUS_NM = 3440.065


def horizontal_distance_nm(
    first: Location,
    second: Location,
) -> float:
    """
    Calculate the great-circle horizontal distance
    between two locations in nautical miles.
    """

    latitude_1 = math.radians(first.latitude)
    latitude_2 = math.radians(second.latitude)

    delta_latitude = math.radians(
        second.latitude - first.latitude,
    )
    delta_longitude = math.radians(
        second.longitude - first.longitude,
    )

    a = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(latitude_1)
        * math.cos(latitude_2)
        * math.sin(delta_longitude / 2) ** 2
    )

    c = 2.0 * math.atan2(
        math.sqrt(a),
        math.sqrt(1.0 - a),
    )

    return EARTH_RADIUS_NM * c