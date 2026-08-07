from knowledge.aircraft import Aircraft
from knowledge.waypoint import Waypoint

from navigation.navigation_math import NavigationMath


class WaypointArrival:

    @staticmethod
    def reached(
        aircraft: Aircraft,
        waypoint: Waypoint,
        tolerance: float,
    ) -> bool:

        distance = NavigationMath.distance(
            aircraft.state.location,
            waypoint.location,
        )

        return distance <= tolerance