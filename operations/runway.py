"""
Active runway selection and departure geometry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from knowledge.geodesy import (
    destination,
    distance_nm,
    initial_bearing_deg,
    location_in_polygon,
)
from knowledge.location import Location
from navigation.heading_math import heading_error
from operations.chart import Aerodrome, Tca

CALM_WIND_KT = 3.0


@dataclass(slots=True)
class SurfaceWind:
    """
    Surface wind: direction the wind blows FROM (deg true), speed kt.
    """

    direction_deg: float
    speed_kt: float

    def label(self) -> str:
        if self.speed_kt < CALM_WIND_KT:
            return "CALM"
        return f"{int(round(self.direction_deg)) % 360:03d}/{int(round(self.speed_kt)):02d}"


@dataclass(slots=True)
class RunwayDirection:
    """
    One take-off direction, grouping parallel runway ends
    (e.g. 03L/03R).
    """

    idents: list[str]
    heading_true: float
    thresholds: list[Location] = field(default_factory=list)
    ends: list[Location] = field(default_factory=list)

    @property
    def label(self) -> str:
        return "/".join(self.idents)


def runway_directions(aerodrome: Aerodrome) -> list[RunwayDirection]:
    directions: list[RunwayDirection] = []
    for runway in aerodrome.runways:
        for ident in (runway.le_ident, runway.he_ident):
            threshold, far_end, heading = runway.end(ident)
            for direction in directions:
                if abs(heading_error(direction.heading_true, heading)) <= 15.0:
                    direction.idents.append(ident)
                    direction.thresholds.append(threshold)
                    direction.ends.append(far_end)
                    break
            else:
                directions.append(
                    RunwayDirection([ident], heading, [threshold], [far_end])
                )
    for direction in directions:
        direction.idents.sort()
    return directions


def headwind(direction: RunwayDirection, wind: SurfaceWind) -> float:
    return wind.speed_kt * math.cos(
        math.radians(wind.direction_deg - direction.heading_true)
    )


def crosswind(direction: RunwayDirection, wind: SurfaceWind) -> float:
    return wind.speed_kt * math.sin(
        math.radians(wind.direction_deg - direction.heading_true)
    )


def select_active(
    aerodrome: Aerodrome,
    wind: SurfaceWind,
    current: str | None = None,
) -> RunwayDirection | None:
    """
    Pick the direction with the largest headwind component. With
    calm wind the current direction is kept (or the first one).
    """

    directions = runway_directions(aerodrome)
    if not directions:
        return None
    if wind.speed_kt < CALM_WIND_KT:
        for direction in directions:
            if direction.label == current:
                return direction
        return directions[0]
    return max(directions, key=lambda d: headwind(d, wind))


def find_direction(aerodrome: Aerodrome, label_or_ident: str) -> RunwayDirection | None:
    for direction in runway_directions(aerodrome):
        if label_or_ident == direction.label or label_or_ident in direction.idents:
            return direction
    return None


def inside_tca(location: Location, tca: Tca) -> bool:
    return any(location_in_polygon(location, s.polygon) for s in tca.sectors)


def tca_exit(
    start: Location,
    toward: Location,
    tca: Tca | None,
    step_nm: float = 0.5,
    max_nm: float = 25.0,
) -> Location:
    """
    First point outside the TCA (laterally) on the great circle from
    `start` toward `toward`, searched up to `max_nm`. TCAs overlap
    nearby MOAs laterally (the boundary is then vertical), so the
    search is capped. Returns `start` when there is no TCA or it is
    already outside.
    """

    if tca is None or not inside_tca(start, tca):
        return start
    bearing = initial_bearing_deg(start, toward)
    total = min(max_nm, distance_nm(start, toward))
    travelled = 0.0
    point = start
    while travelled < total:
        travelled += step_nm
        point = destination(start, bearing, travelled)
        if not inside_tca(point, tca):
            return destination(start, bearing, travelled + 1.0)
    return point


def departure_handoff_point(
    direction: RunwayDirection,
    toward: Location,
    tca: Tca | None,
    climb_out_nm: float = 5.0,
) -> tuple[Location, float]:
    """
    Hand-off point (TCA exit) for a departure: runway heading for
    `climb_out_nm` past the departure end, then direct toward the
    destination (MOA entry) until leaving the TCA.

    Returns (location, heading toward destination).
    """

    end = direction.ends[0]
    climb_out = destination(end, direction.heading_true, climb_out_nm)
    exit_point = tca_exit(climb_out, toward, tca)
    return exit_point, initial_bearing_deg(exit_point, toward)
