import math
from knowledge.location import Location


class NavigationMath:

    @staticmethod
    def bearing(
        origin,
        destination,
    ) -> float:

        delta_lat = (
            destination.latitude
            - origin.latitude
        )

        delta_lon = (
            destination.longitude
            - origin.longitude
        )

        angle = math.degrees(
            math.atan2(
                delta_lon,
                delta_lat,
            )
        )

        return (angle + 360) % 360
    
    
    def distance(
        origin: Location,
        destination: Location,
    ) -> float:

        return math.hypot(
            destination.latitude - origin.latitude,
            destination.longitude - origin.longitude,
        )