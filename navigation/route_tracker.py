from __future__ import annotations

from knowledge.aircraft import Aircraft
from knowledge.nav_mode import NavMode
from knowledge.route_navigation import RouteNavigation
from navigation.waypoint_arrival import WaypointArrival
from runtime.world import World

# Fly-by capture radius in NM. Large enough to contain the turn
# radius of a fighter at transit speed (~1.8 NM at 450 kt / 4 deg/s).
DEFAULT_ARRIVAL_TOLERANCE_NM = 2.5


class RouteTracker:
    """
    Tracks route progress for aircraft following a route.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        tolerance: float = DEFAULT_ARRIVAL_TOLERANCE_NM,
    ) -> None:
        navigation = aircraft.navigation

        if not isinstance(navigation, RouteNavigation):
            return

        if aircraft.nav_mode is not NavMode.LNAV:
            return

        if navigation.completed():
            return

        target = navigation.current_target()

        if target is None:
            return

        if WaypointArrival.reached(
            aircraft,
            target,
            tolerance,
        ):
            navigation.advance()

    @staticmethod
    def update_world(
        world: World,
    ) -> None:
        for aircraft in world.aircraft():
            RouteTracker.update(aircraft)
