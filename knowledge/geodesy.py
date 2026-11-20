"""
Geodesy utilities.

All horizontal distances in the simulator are expressed in
nautical miles (NM), all bearings in degrees true [0, 360),
and all altitudes in feet.
"""

from __future__ import annotations

import math

from knowledge.location import Location

EARTH_RADIUS_NM = 3440.065

FEET_PER_NM = 6076.12


def distance_nm(
    first: Location,
    second: Location,
) -> float:
    """
    Great-circle (haversine) distance in nautical miles.
    """

    lat1 = math.radians(first.latitude)
    lat2 = math.radians(second.latitude)
    dlat = lat2 - lat1
    dlon = math.radians(second.longitude - first.longitude)

    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    )

    return EARTH_RADIUS_NM * 2.0 * math.atan2(
        math.sqrt(a),
        math.sqrt(max(0.0, 1.0 - a)),
    )


def initial_bearing_deg(
    origin: Location,
    destination: Location,
) -> float:
    """
    Initial great-circle bearing (degrees true) from origin
    to destination.
    """

    lat1 = math.radians(origin.latitude)
    lat2 = math.radians(destination.latitude)
    dlon = math.radians(destination.longitude - origin.longitude)

    y = math.sin(dlon) * math.cos(lat2)
    x = (
        math.cos(lat1) * math.sin(lat2)
        - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    )

    if x == 0.0 and y == 0.0:
        return 0.0

    return math.degrees(math.atan2(y, x)) % 360.0


def destination(
    origin: Location,
    bearing_deg: float,
    distance: float,
) -> Location:
    """
    Destination point reached from origin after travelling
    `distance` NM along the great circle with the given
    initial bearing. Altitude is preserved.
    """

    if distance == 0.0:
        return Location(
            latitude=origin.latitude,
            longitude=origin.longitude,
            altitude=origin.altitude,
        )

    angular = distance / EARTH_RADIUS_NM
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(origin.latitude)
    lon1 = math.radians(origin.longitude)

    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular)
        + math.cos(lat1) * math.sin(angular) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )

    return Location(
        latitude=math.degrees(lat2),
        longitude=(math.degrees(lon2) + 540.0) % 360.0 - 180.0,
        altitude=origin.altitude,
    )


class AzimuthalEquidistantProjection:
    """
    Azimuthal equidistant projection around a fixed centre.

    Maps (latitude, longitude) to planar (x, y) coordinates in NM,
    x east and y north. Distances and bearings from the centre are
    exact; distortion stays small over the Korean ADIZ extent.
    """

    __slots__ = ("center",)

    def __init__(self, center: Location) -> None:
        self.center = center

    def to_xy(
        self,
        latitude: float,
        longitude: float,
    ) -> tuple[float, float]:
        point = Location(latitude=latitude, longitude=longitude)
        rng = distance_nm(self.center, point)

        if rng == 0.0:
            return (0.0, 0.0)

        brg = math.radians(initial_bearing_deg(self.center, point))
        return (rng * math.sin(brg), rng * math.cos(brg))

    def to_latlon(
        self,
        x: float,
        y: float,
    ) -> tuple[float, float]:
        rng = math.hypot(x, y)
        brg = math.degrees(math.atan2(x, y)) % 360.0
        point = destination(self.center, brg, rng)
        return (point.latitude, point.longitude)


def point_in_polygon(
    x: float,
    y: float,
    polygon: list[tuple[float, float]],
) -> bool:
    """
    Ray casting point-in-polygon test on planar coordinates.
    """

    inside = False
    count = len(polygon)

    for index in range(count):
        x1, y1 = polygon[index]
        x2, y2 = polygon[(index + 1) % count]

        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside

    return inside


def location_in_polygon(
    location: Location,
    polygon: list[tuple[float, float]],
) -> bool:
    """
    Return True when a location lies inside a polygon given as
    (latitude, longitude) vertices.
    """

    if not polygon:
        return False

    center_lat = sum(p[0] for p in polygon) / len(polygon)
    center_lon = sum(p[1] for p in polygon) / len(polygon)
    projection = AzimuthalEquidistantProjection(
        Location(latitude=center_lat, longitude=center_lon),
    )
    planar = [projection.to_xy(lat, lon) for lat, lon in polygon]
    x, y = projection.to_xy(location.latitude, location.longitude)
    return point_in_polygon(x, y, planar)


def parse_dms(value: str) -> float:
    """
    Parse AIP style coordinates such as '370540N' or '1270154E'.
    """

    value = value.strip().upper()
    hemisphere = value[-1]
    digits = value[:-1]

    if hemisphere in ("N", "S"):
        degrees = int(digits[:2])
        rest = digits[2:]
    else:
        degrees = int(digits[:3])
        rest = digits[3:]

    minutes = int(rest[:2]) if len(rest) >= 2 else 0
    seconds = float(rest[2:]) if len(rest) > 2 else 0.0
    decimal = degrees + minutes / 60.0 + seconds / 3600.0

    if hemisphere in ("S", "W"):
        decimal = -decimal

    return decimal
