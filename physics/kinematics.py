from __future__ import annotations

import math

from knowledge.location import Location


class Kinematics:
    """
    Stateless kinematics utility.
    """

    KNOT_TO_MPS = 0.514444

    FEET_TO_METERS = 0.3048

    METERS_PER_DEGREE = 111_320.0

    @staticmethod
    def move(
        location: Location,
        heading: float,
        ground_speed: float,
        vertical_speed: float = 0.0,
        dt: float = 1.0,
    ) -> Location:
        """
        Move a location using simple point-mass kinematics.

        Parameters
        ----------
        location
            Current aircraft position.

        heading
            Aircraft heading in degrees.

        ground_speed
            Ground speed in knots.

        vertical_speed
            Vertical speed in feet per minute.

        dt
            Elapsed simulation time in seconds.
        """

        if dt <= 0:
            return Location(
                latitude=location.latitude,
                longitude=location.longitude,
                altitude=location.altitude,
            )

        #
        # Horizontal motion
        #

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
            * math.cos(
                math.radians(location.latitude),
            )
        )

        delta_lon = 0.0

        if abs(meters_per_degree_lon) > 1e-9:
            delta_lon = east / meters_per_degree_lon

        #
        # Vertical motion
        #

        delta_altitude = (
            vertical_speed
            * Kinematics.FEET_TO_METERS
            * dt
            / 60.0
        )

        return Location(
            latitude=location.latitude + delta_lat,
            longitude=location.longitude + delta_lon,
            altitude=location.altitude + delta_altitude,
        )