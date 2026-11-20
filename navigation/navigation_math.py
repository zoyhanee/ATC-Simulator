from __future__ import annotations

from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location


class NavigationMath:
    """
    Navigation helpers (great-circle, nautical miles).
    """

    @staticmethod
    def bearing(
        origin: Location,
        destination: Location,
    ) -> float:
        """
        Initial great-circle bearing in degrees true.
        """

        return initial_bearing_deg(origin, destination)

    @staticmethod
    def distance(
        origin: Location,
        destination: Location,
    ) -> float:
        """
        Great-circle distance in nautical miles.
        """

        return distance_nm(origin, destination)
