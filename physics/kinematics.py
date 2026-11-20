from __future__ import annotations

from knowledge.geodesy import destination
from knowledge.location import Location


class Kinematics:
    """
    Stateless point-mass kinematics.

    Units
    -----
    ground speed  : knots (NM / hour)
    vertical speed: feet / minute
    altitude      : feet
    dt            : seconds
    """

    @staticmethod
    def move(
        location: Location,
        heading: float,
        ground_speed: float,
        vertical_speed: float = 0.0,
        dt: float = 1.0,
    ) -> Location:
        """
        Advance a location along a great circle.
        """

        if dt <= 0:
            return Location(
                latitude=location.latitude,
                longitude=location.longitude,
                altitude=location.altitude,
            )

        distance = ground_speed * dt / 3600.0

        moved = destination(
            location,
            heading,
            distance,
        )

        return Location(
            latitude=moved.latitude,
            longitude=moved.longitude,
            altitude=location.altitude + vertical_speed * dt / 60.0,
        )
