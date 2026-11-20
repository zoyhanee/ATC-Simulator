from __future__ import annotations

from knowledge.aircraft import Aircraft
from navigation.navigation_math import NavigationMath


class WaypointArrival:
    """
    Waypoint passage detection.
    """

    @staticmethod
    def reached(
        aircraft: Aircraft,
        waypoint,
        tolerance: float,
    ) -> bool:
        """
        Return True when the aircraft is within `tolerance` NM
        of the waypoint.
        """

        distance = NavigationMath.distance(
            aircraft.state.location,
            waypoint.location,
        )

        return distance <= tolerance
