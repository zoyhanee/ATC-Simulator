from __future__ import annotations

from runtime.world import World
from knowledge.aircraft import Aircraft
from knowledge.route_navigation import RouteNavigation

from navigation.waypoint_arrival import WaypointArrival


class RouteTracker:
    """
    Tracks route progress for an aircraft.
    """

    @staticmethod
    def update(
        aircraft: Aircraft,
        tolerance: float = 0.001,
    ) -> None:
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
        tolerance: float = 0.001,
    ) -> None:
        """
        Update route progress for all aircraft in the world.
        """

        for entity in world.entities.values():

            if isinstance(entity, Aircraft):
                RouteTracker.update(
                    entity,
                    tolerance,
                )