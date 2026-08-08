from __future__ import annotations

from knowledge.route import Route
from knowledge.route_leg import RouteLeg

from scenario.data.waypoints import DOGOS
from scenario.data.waypoints import GUKDO
from scenario.data.waypoints import KARBU
from scenario.data.waypoints import OLMEN
from scenario.data.waypoints import TESAT


"""
Sample routes used by built-in scenarios.

These routes are placeholders for early development and
can later be replaced by real STAR/SID procedures.
"""


RKSI_SIMPLE_ARRIVAL = Route(
    legs=[
        RouteLeg(
            start=None,
            end=DOGOS,
        ),
        RouteLeg(
            start=DOGOS,
            end=GUKDO,
        ),
        RouteLeg(
            start=GUKDO,
            end=KARBU,
        ),
    ],
)


RKSI_SIMPLE_DEPARTURE = Route(
    legs=[
        RouteLeg(
            start=None,
            end=KARBU,
        ),
        RouteLeg(
            start=KARBU,
            end=OLMEN,
        ),
        RouteLeg(
            start=OLMEN,
            end=TESAT,
        ),
    ],
)