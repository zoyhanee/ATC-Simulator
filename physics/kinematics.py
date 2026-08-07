from __future__ import annotations

import math

from knowledge.location import Location


class Kinematics:
    """
    Stateless kinematics utility.
    """

    KNOT_TO_MPS = 0.514444
    METERS_PER_DEGREE = 111_320.0

    @staticmethod
    def move(
        location: Location,
        heading: float,
        ground_speed: float,
        dt: float,
    ) -> Location:

        if ground_speed <= 0 or dt <= 0:
            return Location(
                latitude=location.latitude,
                longitude=location.longitude,
                altitude=location.altitude,
            )

        distance = (
            ground_speed
            * Kinematics.KNOT_TO_MPS
            * dt
        )

        heading_rad = math.radians(heading)

        north = distance * math.cos(heading_rad)
        east = distance * math.sin(heading_rad)

        delta_lat = north / Kinematics.METERS_PER_DEGREE

        meters_per_degree_lon = (
            Kinematics.METERS_PER_DEGREE
            * math.cos(math.radians(location.latitude))
        )

        delta_lon = 0.0

        if abs(meters_per_degree_lon) > 1e-9:
            delta_lon = east / meters_per_degree_lon

        return Location(
            latitude=location.latitude + delta_lat,
            longitude=location.longitude + delta_lon,
            altitude=location.altitude,
        )