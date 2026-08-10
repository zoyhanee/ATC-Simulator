from __future__ import annotations

from knowledge.aircraft import Aircraft
from knowledge.route_navigation import RouteNavigation
from navigation.waypoint_arrival import WaypointArrival
from runtime.world import World


class RouteTracker:
    """
    Tracks route progress for aircraft following a route.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        tolerance: float = 0.002,
    ) -> None:
        """
        Advance the active route leg when the current waypoint
        has been reached.
        """

        navigation = aircraft.navigation

        if not isinstance(navigation, RouteNavigation):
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
        """
        Update route progress for all aircraft in the world.
        """

        for aircraft in world.aircraft():
            RouteTracker.update(aircraft)