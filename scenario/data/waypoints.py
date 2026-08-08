from __future__ import annotations

from knowledge.location import Location
from knowledge.waypoint import Waypoint


"""
Sample waypoints used by built-in scenarios.

These are placeholder waypoints for early development.
They can later be replaced with AIRAC navigation data.
"""


DOGOS = Waypoint(
    identifier="DOGOS",
    location=Location(
        latitude=37.8000,
        longitude=126.5000,
    ),
)

GUKDO = Waypoint(
    identifier="GUKDO",
    location=Location(
        latitude=37.4500,
        longitude=126.9000,
    ),
)

KARBU = Waypoint(
    identifier="KARBU",
    location=Location(
        latitude=37.1000,
        longitude=127.2000,
    ),
)

OLMEN = Waypoint(
    identifier="OLMEN",
    location=Location(
        latitude=36.8000,
        longitude=127.5000,
    ),
)

TESAT = Waypoint(
    identifier="TESAT",
    location=Location(
        latitude=36.5000,
        longitude=128.0000,
    ),
)